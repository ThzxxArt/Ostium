"""Encrypted, portable backups.

Format ``OSTB1``:

    magic (5) | salt (16) | nonce (12) | AES-256-GCM(tar.gz)

The password is stretched with scrypt. The archive contains a JSON database
dump, certificates, the applied data-plane config and the field-encryption key
needed to decrypt credentials after a restore.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, timedelta
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from django.conf import settings
from django.core.management import call_command
from django.utils import timezone

from ostium import paths
from ostium.version import __version__

from .models import Backup

MAGIC = b"OSTB1"
SALT_BYTES = 16
NONCE_BYTES = 12
logger = logging.getLogger("ostium.operations.backup")


class BackupError(RuntimeError):
    pass


MIN_PASSWORD_LENGTH = 12
BACKUP_STALE_HOURS = 30
BACKUP_VERIFY_HOURS = 24
BACKUP_COPY_TIMEOUT = 300


@dataclass(slots=True)
class CopyResult:
    configured: bool
    ok: bool
    detail: str
    returncode: int | None = None
    duration_ms: int = 0


def backup_password_path() -> Path:
    return paths.backup_password_path()


def get_backup_password() -> str:
    """Return the automatic-backup password.

    Environment takes precedence; the settings-page file is the fallback. The
    password is deliberately never stored in the database or in a backup.
    """

    from_env = os.environ.get("OSTIUM_BACKUP_PASSWORD", "").strip()
    if from_env:
        return from_env
    try:
        value = backup_password_path().read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return value if len(value) >= MIN_PASSWORD_LENGTH else ""


def backup_password_source() -> str:
    if os.environ.get("OSTIUM_BACKUP_PASSWORD", "").strip():
        return "env"
    try:
        value = backup_password_path().read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return "file" if len(value) >= MIN_PASSWORD_LENGTH else ""


def save_backup_password(password: str) -> None:
    password = password.strip()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise BackupError(f"Backup password must be at least {MIN_PASSWORD_LENGTH} characters.")
    paths.ensure()
    path = backup_password_path()
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(password + "\n", encoding="utf-8")
    paths.secure_file(temp)
    temp.replace(path)
    paths.secure_file(path)


def clear_backup_password() -> None:
    backup_password_path().unlink(missing_ok=True)


def _derive(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(password.encode("utf-8"))


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes, mode: int = 0o600) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    info.mtime = int(timezone.now().timestamp())
    tar.addfile(info, io.BytesIO(data))


def _add_path(tar: tarfile.TarFile, path: Path, arcname: str) -> None:
    if not path.exists():
        return
    if path.is_dir():
        for child in sorted(path.rglob("*")):
            if child.is_file():
                _add_path(tar, child, f"{arcname}/{child.relative_to(path)}")
        return
    info = tarfile.TarInfo(arcname)
    info.size = path.stat().st_size
    info.mode = 0o600
    info.mtime = int(path.stat().st_mtime)
    with path.open("rb") as handle:
        tar.addfile(info, handle)


def _database_dump() -> bytes:
    buffer = io.StringIO()
    call_command(
        "dumpdata",
        format="json",
        indent=2,
        stdout=buffer,
        # Content types and permissions are part of the snapshot: auditlog
        # entries reference them, and a dump without them cannot be loaded
        # back without dangling foreign keys.
        exclude=["sessions", "admin", "django_q"],
    )
    return buffer.getvalue().encode("utf-8")


def create_backup(*, password: str, note: str = "", actor=None) -> Backup:
    if len(password) < 12:
        raise BackupError("Backup password must be at least 12 characters.")
    if not password:
        raise BackupError("Backup password is required.")
    paths.ensure()
    now = timezone.now()
    timestamp = now.astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    filename = f"ostium-backup-{timestamp}.ostb"
    target = paths.backups_dir() / filename
    counter = 1
    while target.exists() or Backup.objects.filter(filename=filename).exists():
        filename = f"ostium-backup-{timestamp}-{counter}.ostb"
        target = paths.backups_dir() / filename
        counter += 1

    with tempfile.TemporaryDirectory(prefix="ostium-backup-") as tempdir:
        temp = Path(tempdir)
        db_bytes = _database_dump()
        (temp / "database.json").write_bytes(db_bytes)
        manifest = {
            "format": 1,
            "product": "ostium-server",
            "version": __version__,
            "created_at": now.isoformat(),
            "field_key": settings.OSTIUM_FIELD_KEY,
            "database_sha256": hashlib.sha256(db_bytes).hexdigest(),
        }
        (temp / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        raw = temp / "payload.tar.gz"
        with tarfile.open(raw, "w:gz") as tar:
            tar.add(temp / "manifest.json", arcname="manifest.json")
            tar.add(temp / "database.json", arcname="database.json")
            _add_path(tar, paths.certs_dir(), "certs")
            _add_path(tar, paths.config_path(), "runtime/config.json")
        payload = raw.read_bytes()

    salt = os.urandom(SALT_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(_derive(password, salt)).encrypt(nonce, payload, MAGIC)
    blob = MAGIC + salt + nonce + ciphertext
    target.write_bytes(blob)
    paths.secure_file(target)
    digest = hashlib.sha256(blob).hexdigest()

    backup = Backup.objects.create(
        filename=filename,
        size=len(blob),
        sha256=digest,
        encrypted=True,
        note=note,
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    return backup


def decrypt_archive(data: bytes, password: str) -> bytes:
    if not data.startswith(MAGIC):
        raise BackupError("Not an Ostium backup file.")
    offset = len(MAGIC)
    salt = data[offset : offset + SALT_BYTES]
    nonce = data[offset + SALT_BYTES : offset + SALT_BYTES + NONCE_BYTES]
    ciphertext = data[offset + SALT_BYTES + NONCE_BYTES :]
    try:
        return AESGCM(_derive(password, salt)).decrypt(nonce, ciphertext, MAGIC)
    except Exception as exc:
        raise BackupError("Could not decrypt the backup. Check the password and file integrity.") from exc


def backup_file_path(filename: str) -> Path:
    """Resolve a backup filename without allowing path traversal."""

    name = Path(filename).name
    if not name or name != filename or name in {".", ".."}:
        raise BackupError("Invalid backup filename.")
    return paths.backups_dir() / name


def _validate_database_fixture(path: Path) -> None:
    """Ensure database.json is a loadable Django fixture without saving it."""

    from django.core import serializers

    try:
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError("Database dump is not valid JSON.") from exc
    if not isinstance(payload, list):
        raise BackupError("Database dump is not a JSON list.")
    try:
        list(serializers.deserialize("json", text))
    except Exception as exc:
        raise BackupError("Database dump is not a valid Django fixture.") from exc


def verify_backup_file(source: Path, *, password: str) -> dict:
    """Decrypt and validate a backup without touching live state.

    The archive is extracted into a temporary directory only. No database,
    certificate or runtime configuration is modified.
    """

    if not source.is_file():
        raise BackupError("Backup file is missing.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise BackupError(f"Backup password must be at least {MIN_PASSWORD_LENGTH} characters.")
    payload = decrypt_archive(source.read_bytes(), password)
    with tempfile.TemporaryDirectory(prefix="ostium-verify-") as tempdir:
        staging = Path(tempdir)
        try:
            with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
                for member in tar.getmembers():
                    member_path = Path(member.name)
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise BackupError("Backup contains an unsafe path.")
                tar.extractall(staging, filter="data")  # nosec B202
        except (tarfile.TarError, OSError) as exc:
            raise BackupError("Backup archive is not readable.") from exc

        manifest_path = staging / "manifest.json"
        if not manifest_path.is_file():
            raise BackupError("Backup manifest is missing.")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BackupError("Backup manifest is invalid.") from exc
        if manifest.get("product") != "ostium-server" or manifest.get("format") != 1:
            raise BackupError("Unsupported backup format.")

        database_path = staging / "database.json"
        if not database_path.is_file():
            raise BackupError("Database dump is missing from the backup.")
        digest = hashlib.sha256(database_path.read_bytes()).hexdigest()
        if digest != manifest.get("database_sha256"):
            raise BackupError("Database checksum does not match the manifest.")
        _validate_database_fixture(database_path)

        certs = 0
        cert_root = staging / "certs"
        if cert_root.is_dir():
            certs = sum(1 for item in cert_root.rglob("*") if item.is_file())
        return {
            "valid": True,
            "version": manifest.get("version", ""),
            "created_at": manifest.get("created_at", ""),
            "database_sha256": digest,
            "certs": certs,
            "has_runtime_config": (staging / "runtime" / "config.json").is_file(),
            "manifest": manifest,
        }


def create_pre_restore_backup(*, password: str, actor=None) -> Backup:
    """Create a safety snapshot before a destructive restore."""

    from .services import record_audit

    try:
        backup = create_backup(password=get_backup_password() or password, note="pre-restore", actor=actor)
    except Exception as exc:
        record_audit(
            action="backup.failed",
            actor=actor,
            target="pre-restore",
            detail={"note": "pre-restore", "error": str(exc)[:500]},
        )
        raise BackupError(f"Could not create the pre-restore safety backup: {exc}") from exc
    record_audit(
        action="backup.created",
        actor=actor,
        target=backup.filename,
        detail={"note": "pre-restore", "size": backup.size},
    )
    return backup


def delete_backup(backup: Backup, *, actor=None) -> None:
    """Delete a backup record and its archive file."""

    filename = backup.filename
    backup_file_path(filename).unlink(missing_ok=True)
    backup.delete()
    from .services import record_audit

    record_audit(action="backup.deleted", actor=actor, target=filename)


def _reregister_backup(backup: Backup) -> None:
    """Keep the pre-restore snapshot visible after the database is replaced."""

    Backup.objects.update_or_create(
        filename=backup.filename,
        defaults={
            "size": backup.size,
            "sha256": backup.sha256,
            "encrypted": True,
            "note": backup.note,
            "created_at": backup.created_at,
            # The restored database may not contain the administrator who
            # triggered the restore, so avoid a dangling foreign key.
            "created_by": None,
        },
    )


def restore_from_file(source: Path, *, password: str, actor=None, dry_run: bool = False) -> dict:
    """Validate and optionally restore a backup file.

    A real restore first creates a ``pre-restore`` snapshot. If that snapshot
    fails the restore is aborted, leaving the current instance untouched.
    """

    verification = verify_backup_file(source, password=password)
    if dry_run:
        return {"dry_run": True, "verification": verification, "safety": ""}

    from .services import record_audit

    safety = create_pre_restore_backup(password=password, actor=actor)
    try:
        restore_file(source, password=password, actor=actor)
    except Exception as exc:
        record_audit(
            action="backup.failed",
            target=source.name,
            detail={"note": "restore", "error": str(exc)[:500]},
        )
        raise
    _reregister_backup(safety)
    # The restored database may predate the snapshot, so recreate its audit
    # event as well as its row.
    record_audit(
        action="backup.created",
        target=safety.filename,
        detail={"note": "pre-restore", "size": safety.size},
    )
    record_audit(
        action="backup.restored",
        target=source.name,
        detail={
            "requested_by": getattr(actor, "get_username", lambda: "")(),
            "pre_restore": safety.filename,
        },
    )
    return {"dry_run": False, "verification": verification, "safety": safety.filename}


def restore_backup(backup: Backup, *, password: str, actor=None) -> dict:
    return restore_from_file(backup_file_path(backup.filename), password=password, actor=actor)


def backup_copy_command() -> str:
    """Return the optional offsite copy command from the worker environment."""

    return os.environ.get("OSTIUM_BACKUP_COPY_COMMAND", "").strip()


def _copy_argv(command: str, source: Path) -> list[str]:
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        raise BackupError("OSTIUM_BACKUP_COPY_COMMAND cannot be parsed.") from exc
    replaced = False
    for index, token in enumerate(argv):
        if "{file}" in token:
            argv[index] = token.replace("{file}", str(source))
            replaced = True
    if not replaced:
        argv.append(str(source))
    return argv


def run_backup_copy(source: Path, *, actor=None, request=None) -> CopyResult:
    """Run the configured copy command without a shell or secret-bearing args."""

    from .services import record_audit

    command = backup_copy_command()
    if not command:
        return CopyResult(False, False, "OSTIUM_BACKUP_COPY_COMMAND is not configured.")
    if not source.is_file():
        detail = f"Backup file is missing: {source.name}"
        record_audit(
            action="backup.copy_failed",
            request=request,
            actor=actor,
            target=source.name[:200],
            detail={"error": detail},
        )
        return CopyResult(True, False, detail)

    try:
        argv = _copy_argv(command, source)
    except BackupError as exc:
        record_audit(
            action="backup.copy_failed",
            request=request,
            actor=actor,
            target=source.name[:200],
            detail={"error": str(exc)},
        )
        return CopyResult(True, False, str(exc))

    started = time.monotonic()
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=BACKUP_COPY_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        detail = f"Offsite copy timed out after {BACKUP_COPY_TIMEOUT} seconds."
        record_audit(
            action="backup.copy_failed",
            request=request,
            actor=actor,
            target=source.name[:200],
            detail={"error": detail},
        )
        return CopyResult(True, False, detail)
    except OSError as exc:
        detail = f"Could not start the offsite copy command: {exc}"
        record_audit(
            action="backup.copy_failed",
            request=request,
            actor=actor,
            target=source.name[:200],
            detail={"error": detail[:300]},
        )
        return CopyResult(True, False, detail)

    duration_ms = int((time.monotonic() - started) * 1000)
    if completed.returncode == 0:
        record_audit(
            action="backup.copied",
            request=request,
            actor=actor,
            target=source.name[:200],
            detail={"duration_ms": duration_ms},
        )
        return CopyResult(
            True,
            True,
            f"Offsite copy completed for {source.name}.",
            returncode=0,
            duration_ms=duration_ms,
        )

    detail = f"Offsite copy failed with exit code {completed.returncode}."
    record_audit(
        action="backup.copy_failed",
        request=request,
        actor=actor,
        target=source.name[:200],
        detail={"returncode": completed.returncode, "duration_ms": duration_ms},
    )
    return CopyResult(True, False, detail, returncode=completed.returncode, duration_ms=duration_ms)


def backup_copy_status() -> dict:
    from .models import AuditEvent

    last = AuditEvent.objects.filter(action__in=("backup.copied", "backup.copy_failed")).order_by("-created_at").first()
    return {
        "configured": bool(backup_copy_command()),
        "last_at": last.created_at if last is not None else None,
        "last_ok": last.action == "backup.copied" if last is not None else False,
        "last_failed": last.action == "backup.copy_failed" if last is not None else False,
    }


def backup_health() -> dict:
    """Return the automatic-backup health state shared by UI, doctor and worker."""

    from constance import config
    from django.utils import timezone

    from .models import AuditEvent

    enabled = bool(config.auto_backup_enabled)
    password_configured = bool(get_backup_password())
    latest = Backup.objects.filter(note__startswith="auto:").order_by("-created_at", "-id").first()
    now = timezone.now()
    age_hours = None
    path_exists = False
    last_event = None
    verified_at = None
    failed_at = None
    if latest is not None:
        age_hours = (now - latest.created_at).total_seconds() / 3600
        path_exists = backup_file_path(latest.filename).is_file()
        last_event = (
            AuditEvent.objects.filter(
                target=latest.filename,
                action__in=("backup.verified", "backup.verify_failed"),
            )
            .order_by("-created_at")
            .first()
        )
        if last_event is not None:
            if last_event.action == "backup.verified":
                verified_at = last_event.created_at
            else:
                failed_at = last_event.created_at
    last_attempt_at = last_event.created_at if last_event is not None else None
    verified_recent = bool(verified_at and (now - verified_at).total_seconds() < BACKUP_VERIFY_HOURS * 3600)
    needs_verify = bool(
        enabled
        and latest
        and path_exists
        and not verified_recent
        and not (last_attempt_at and (now - last_attempt_at).total_seconds() < BACKUP_VERIFY_HOURS * 3600)
    )
    return {
        "enabled": enabled,
        "password_configured": password_configured,
        "latest": latest,
        "path_exists": path_exists,
        "age_hours": age_hours,
        "stale": bool(enabled and latest and age_hours is not None and age_hours > BACKUP_STALE_HOURS),
        "missing": bool(latest and not path_exists),
        "verified_at": verified_at,
        "failed_at": failed_at,
        "last_attempt_at": last_attempt_at,
        "verified_recent": verified_recent,
        "needs_verify": needs_verify,
        "verify_ok": verified_at is not None and (failed_at is None or verified_at > failed_at),
    }


def backup_overview() -> dict:
    """Build the read-only backup status card without exposing secrets."""

    from django.db.models import Sum
    from django.utils import timezone

    health = backup_health()
    enabled = health["enabled"]
    latest_auto = health["latest"]
    now = timezone.now()
    next_auto_at = None
    if enabled:
        if latest_auto and latest_auto.created_at + timedelta(hours=23) > now:
            next_auto_at = latest_auto.created_at + timedelta(hours=23)
        else:
            # The worker checks every five minutes; the next check will create
            # the overdue backup.
            next_auto_at = now + timedelta(minutes=5)
    next_auto_label = ""
    if next_auto_at is not None:
        seconds = max(0, int((next_auto_at - now).total_seconds()))
        if seconds < 60:
            next_auto_label = "即将检查"
        elif seconds < 3600:
            next_auto_label = f"{seconds // 60} 分钟后"
        elif seconds < 86400:
            next_auto_label = f"{seconds // 3600} 小时后"
        else:
            next_auto_label = f"{seconds // 86400} 天后"
    total_size = Backup.objects.aggregate(total=Sum("size"))["total"] or 0
    copy = backup_copy_status()
    try:
        disk = shutil.disk_usage(paths.backups_dir())
    except OSError:
        disk = shutil.disk_usage(paths.data_dir())
    return {
        "enabled": enabled,
        "copy_configured": copy["configured"],
        "copy_last_at": copy["last_at"],
        "copy_last_ok": copy["last_ok"],
        "copy_last_failed": copy["last_failed"],
        "latest_auto": latest_auto,
        "latest_auto_verified_at": health["verified_at"],
        "latest_auto_verify_failed_at": health["failed_at"],
        "latest_auto_verify_ok": health["verify_ok"],
        "latest_auto_missing": health["missing"],
        "latest_auto_stale": health["stale"],
        "latest_auto_age_hours": health["age_hours"],
        "password_configured": health["password_configured"],
        "next_auto_at": next_auto_at,
        "next_auto_label": next_auto_label,
        "total_count": Backup.objects.count(),
        "total_size": total_size,
        "disk_free": disk.free,
        "disk_total": disk.total,
        "password_source": backup_password_source(),
        "disk_usage": disk,
        "directory": str(paths.backups_dir()),
    }


def _reencrypt_with_field_key(backup_key: str) -> bool:
    """Re-encrypt restored rows with the host's current field key.

    Backups are portable: the archive contains the field key that was active
    when it was created. Restoring on a host with a different key must not
    leave credentials undecryptable.
    """

    import base64

    from django.db import transaction

    from ostium.accounts.crypto import decrypt_json, decrypt_text, encrypt_json, encrypt_text
    from ostium.proxy.models import Inbound, ProxyUser

    if backup_key == settings.OSTIUM_FIELD_KEY:
        return False
    try:
        if len(base64.b64decode(backup_key)) != 32:
            raise ValueError
    except Exception as exc:
        raise BackupError("Backup manifest contains an invalid field key.") from exc

    current_key = settings.OSTIUM_FIELD_KEY
    try:
        settings.OSTIUM_FIELD_KEY = backup_key
        users = list(ProxyUser.objects.all())
        inbounds = list(Inbound.objects.all())
        plain_users = [
            (
                user.pk,
                decrypt_text(user, "password_enc", user.password_enc),
                decrypt_text(user, "ss_password_enc", user.ss_password_enc),
                decrypt_text(user, "subscription_token_enc", user.subscription_token_enc),
            )
            for user in users
        ]
        plain_inbounds = [(inbound.pk, decrypt_json(inbound, "params_enc", inbound.params_enc)) for inbound in inbounds]
    except Exception as exc:
        raise BackupError(
            "The backup was encrypted with a different field key and its credentials could not be read."
        ) from exc
    finally:
        settings.OSTIUM_FIELD_KEY = current_key

    with transaction.atomic():
        for pk, password, ss_password, token in plain_users:
            user = ProxyUser(pk=pk)
            ProxyUser.objects.filter(pk=pk).update(
                password_enc=encrypt_text(user, "password_enc", password),
                ss_password_enc=encrypt_text(user, "ss_password_enc", ss_password),
                subscription_token_enc=encrypt_text(user, "subscription_token_enc", token),
            )
        for pk, params in plain_inbounds:
            inbound = Inbound(pk=pk)
            Inbound.objects.filter(pk=pk).update(params_enc=encrypt_json(inbound, "params_enc", params))
    return True


def restore_file(source: Path, *, password: str, actor=None) -> None:
    if not source.is_file():
        raise BackupError("Backup file is missing.")
    payload = decrypt_archive(source.read_bytes(), password)
    with tempfile.TemporaryDirectory(prefix="ostium-restore-") as tempdir:
        staging = Path(tempdir)
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
            for member in tar.getmembers():
                member_path = Path(member.name)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise BackupError("Backup contains an unsafe path.")
            # Members are validated above (no absolute paths, no traversal);
            # Python's data filter is a second layer of defence.
            tar.extractall(staging, filter="data")  # nosec B202

        manifest_path = staging / "manifest.json"
        if not manifest_path.is_file():
            raise BackupError("Backup manifest is missing.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("product") != "ostium-server" or manifest.get("format") != 1:
            raise BackupError("Unsupported backup format.")
        database_path = staging / "database.json"
        if not database_path.is_file():
            raise BackupError("Database dump is missing from the backup.")
        digest = hashlib.sha256(database_path.read_bytes()).hexdigest()
        if digest != manifest.get("database_sha256"):
            raise BackupError("Database checksum does not match the manifest.")

        # Flush is destructive and loaddata has its own transaction. Keep a
        # dump of the current database so a malformed or incompatible backup
        # cannot leave the instance with an empty database.
        safety_path = staging / "previous-database.json"
        safety_path.write_bytes(_database_dump())
        try:
            # inhibit_post_migrate keeps the content-type table empty so the
            # snapshot can restore it with the exact IDs referenced by auditlog.
            call_command("flush", interactive=False, verbosity=0, inhibit_post_migrate=True)
            call_command("loaddata", str(database_path), verbosity=0)
            call_command("migrate", interactive=False, verbosity=0)
            reencrypted = _reencrypt_with_field_key(str(manifest.get("field_key") or ""))
        except Exception as exc:
            try:
                call_command("flush", interactive=False, verbosity=0, inhibit_post_migrate=True)
                call_command("loaddata", str(safety_path), verbosity=0)
                call_command("migrate", interactive=False, verbosity=0)
            except Exception as rollback_exc:
                logger.exception("backup restore rollback failed")
                raise BackupError(
                    "Restore failed and the previous database could not be restored automatically. "
                    "Keep the backup file and restore it manually."
                ) from rollback_exc
            raise BackupError("Restore failed; the previous database was restored.") from exc

        if reencrypted:
            from .services import record_audit

            # The restored database may not contain the administrator who
            # started the restore, so do not create a dangling actor FK.
            record_audit(
                action="backup.field_key_reencrypted",
                actor=None,
                target=source.name,
                detail={"requested_by": getattr(actor, "get_username", lambda: "")()},
            )

        source_certs = staging / "certs"
        if source_certs.is_dir():
            for folder in source_certs.iterdir():
                if not folder.is_dir():
                    continue
                target = paths.certs_dir() / folder.name
                target.mkdir(parents=True, exist_ok=True)
                try:
                    target.chmod(0o700)
                except OSError:
                    pass
                for item in folder.iterdir():
                    if item.is_file():
                        destination = target / item.name
                        destination.write_bytes(item.read_bytes())
                        paths.secure_file(destination)

        config_file = staging / "runtime" / "config.json"
        if config_file.is_file():
            paths.runtime_dir().mkdir(parents=True, exist_ok=True)
            target_config = paths.config_path()
            target_config.write_bytes(config_file.read_bytes())
            paths.secure_file(target_config)

    Backup.objects.filter(filename=source.name).update(restored_at=timezone.now())
    from .models import RuntimeState

    RuntimeState.mark_desired()
