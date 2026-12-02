"""Backup lifecycle: verify, download, delete, status and restore safety."""

from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile

import pytest
from django.core.management import call_command
from django.urls import reverse

from ostium import paths
from ostium.operations.backup import (
    MAGIC,
    BackupError,
    _derive,
    backup_overview,
    create_backup,
    get_backup_password,
    restore_from_file,
    save_backup_password,
    verify_backup_file,
)
from ostium.operations.models import AuditEvent, Backup


def _archive(members: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, content in members:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def _encrypted(payload: bytes, password: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = os.urandom(16)
    nonce = os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_derive(password, salt)).encrypt(nonce, payload, MAGIC)


def _manifest(database: bytes, **extra) -> bytes:
    data = {
        "format": 1,
        "product": "ostium-server",
        "version": "0.2.15",
        "created_at": "2026-11-30T00:00:00+00:00",
        "database_sha256": hashlib.sha256(database).hexdigest(),
    }
    data.update(extra)
    return json.dumps(data).encode()


@pytest.mark.django_db
def test_verify_backup_file_success(settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    result = verify_backup_file(paths.backups_dir() / backup.filename, password="a-long-backup-password")
    assert result["valid"] is True
    assert result["version"]
    assert result["created_at"]
    assert len(result["database_sha256"]) == 64
    assert result["manifest"]["product"] == "ostium-server"


@pytest.mark.django_db
def test_verify_backup_file_rejects_wrong_password(settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password")
    backup = Backup.objects.get()
    with pytest.raises(BackupError, match="Could not decrypt"):
        verify_backup_file(paths.backups_dir() / backup.filename, password="wrong-password")


@pytest.mark.django_db
def test_verify_backup_file_rejects_bad_magic(tmp_path):
    path = tmp_path / "bad.ostb"
    path.write_bytes(b"NOPE1" + b"x" * 32)
    with pytest.raises(BackupError, match="Not an Ostium backup"):
        verify_backup_file(path, password="a-long-backup-password")


@pytest.mark.django_db
def test_verify_backup_file_missing_manifest(tmp_path):
    path = tmp_path / "missing.ostb"
    database = b"[]"
    payload = _archive([("database.json", database)])
    path.write_bytes(_encrypted(payload, "a-long-backup-password"))
    with pytest.raises(BackupError, match="manifest is missing"):
        verify_backup_file(path, password="a-long-backup-password")


@pytest.mark.django_db
def test_verify_backup_file_checksum_mismatch(tmp_path):
    path = tmp_path / "checksum.ostb"
    database = b"[]"
    payload = _archive(
        [
            ("manifest.json", _manifest(database, database_sha256="0" * 64)),
            ("database.json", database),
        ]
    )
    path.write_bytes(_encrypted(payload, "a-long-backup-password"))
    with pytest.raises(BackupError, match="checksum"):
        verify_backup_file(path, password="a-long-backup-password")


@pytest.mark.django_db
def test_verify_backup_file_rejects_non_list_fixture(tmp_path):
    path = tmp_path / "non-list-fixture.ostb"
    database = b'{"model": "proxy.proxyuser"}'
    payload = _archive(
        [
            ("manifest.json", _manifest(database)),
            ("database.json", database),
        ]
    )
    path.write_bytes(_encrypted(payload, "a-long-backup-password"))
    with pytest.raises(BackupError, match="JSON list"):
        verify_backup_file(path, password="a-long-backup-password")


@pytest.mark.django_db
def test_verify_backup_file_rejects_invalid_fixture(tmp_path):
    path = tmp_path / "invalid-fixture.ostb"
    database = b'[{"model": "not.a.real.model", "fields": {}}]'
    payload = _archive(
        [
            ("manifest.json", _manifest(database)),
            ("database.json", database),
        ]
    )
    path.write_bytes(_encrypted(payload, "a-long-backup-password"))
    with pytest.raises(BackupError, match="valid Django fixture"):
        verify_backup_file(path, password="a-long-backup-password")


@pytest.mark.django_db
def test_verify_backup_file_rejects_path_traversal(tmp_path):
    path = tmp_path / "traversal.ostb"
    database = b"[]"
    payload = _archive(
        [
            ("manifest.json", _manifest(database)),
            ("database.json", database),
            ("../escape.txt", b"nope"),
        ]
    )
    path.write_bytes(_encrypted(payload, "a-long-backup-password"))
    with pytest.raises(BackupError, match="unsafe path"):
        verify_backup_file(path, password="a-long-backup-password")
    assert not (tmp_path.parent / "escape.txt").exists()


@pytest.mark.django_db
def test_verify_backup_file_unreadable_archive(tmp_path):
    path = tmp_path / "broken.ostb"
    path.write_bytes(_encrypted(b"not a tar", "a-long-backup-password"))
    with pytest.raises(BackupError, match="not readable"):
        verify_backup_file(path, password="a-long-backup-password")


@pytest.mark.django_db
def test_backup_detail_renders(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = admin_client.get(reverse("console:backup_detail", args=[backup.pk]))
    assert response.status_code == 200
    assert backup.filename in response.content.decode()
    assert "验证备份" in response.content.decode()


@pytest.mark.django_db
def test_backup_detail_unknown_action(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = admin_client.post(reverse("console:backup_detail", args=[backup.pk]), {"action": "delete"})
    assert response.status_code == 400


@pytest.mark.django_db
def test_verify_backup_file_missing(tmp_path):
    with pytest.raises(BackupError, match="missing"):
        verify_backup_file(tmp_path / "missing.ostb", password="a-long-backup-password")


@pytest.mark.django_db
def test_backup_overview_disabled_has_no_next_run(settings, tmp_path):
    from constance import config

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = False
    overview = backup_overview()
    assert overview["enabled"] is False
    assert overview["next_auto_at"] is None


@pytest.mark.django_db
def test_backup_detail_verify_success_and_audit(admin_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_PASSWORD", raising=False)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = admin_client.post(
        reverse("console:backup_detail", args=[backup.pk]),
        {"action": "verify", "password": "a-long-backup-password"},
    )
    assert response.status_code == 200
    assert response.context["verification"]["valid"] is True
    event = AuditEvent.objects.get(action="backup.verified")
    assert event.target == backup.filename
    assert "a-long-backup-password" not in json.dumps(event.detail)


@pytest.mark.django_db
def test_backup_detail_verify_failure_and_audit(admin_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_PASSWORD", raising=False)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = admin_client.post(
        reverse("console:backup_detail", args=[backup.pk]),
        {"action": "verify", "password": "wrong-password"},
    )
    assert response.status_code == 200
    assert "Could not decrypt" in response.context["verify_error"]
    event = AuditEvent.objects.get(action="backup.verify_failed")
    assert "wrong-password" not in json.dumps(event.detail)


@pytest.mark.django_db
def test_backup_detail_verify_uses_saved_password(admin_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_PASSWORD", raising=False)
    save_backup_password("a-long-backup-password")
    create_backup(password="a-long-backup-password", note="auto:test")
    backup = Backup.objects.get()
    response = admin_client.post(reverse("console:backup_detail", args=[backup.pk]), {"action": "verify"})
    assert response.status_code == 200
    assert response.context["verification"]["valid"] is True


@pytest.mark.django_db
def test_backup_detail_verify_without_any_password(admin_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_PASSWORD", raising=False)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = admin_client.post(reverse("console:backup_detail", args=[backup.pk]), {"action": "verify"})
    assert response.status_code == 200
    assert "请输入备份密码" in response.content.decode()
    assert not AuditEvent.objects.filter(action__startswith="backup.verify").exists()


@pytest.mark.django_db
def test_backup_download_and_audit(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = admin_client.get(reverse("console:backup_download", args=[backup.pk]))
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith("attachment;")
    content = b"".join(response.streaming_content)
    assert content.startswith(MAGIC)
    assert AuditEvent.objects.filter(action="backup.downloaded", target=backup.filename).exists()


@pytest.mark.django_db
def test_backup_download_requires_login(client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    response = client.get(reverse("console:backup_download", args=[backup.pk]))
    assert response.status_code == 302
    assert "login" in response["Location"]


@pytest.mark.django_db
def test_backup_download_missing_file_404(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    (paths.backups_dir() / backup.filename).unlink()
    response = admin_client.get(reverse("console:backup_download", args=[backup.pk]))
    assert response.status_code == 404
    assert not AuditEvent.objects.filter(action="backup.downloaded").exists()


@pytest.mark.django_db
def test_backup_download_rejects_traversal_filename(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    backup = Backup.objects.create(filename="../outside.ostb", size=1)
    response = admin_client.get(reverse("console:backup_download", args=[backup.pk]))
    assert response.status_code == 404


@pytest.mark.django_db
def test_backup_delete_removes_file_and_audits(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    path = paths.backups_dir() / backup.filename
    response = admin_client.post(reverse("console:backup_delete", args=[backup.pk]))
    assert response.status_code == 302
    assert not path.exists()
    assert not Backup.objects.filter(pk=backup.pk).exists()
    assert AuditEvent.objects.filter(action="backup.deleted", target=backup.filename).exists()


@pytest.mark.django_db
def test_backup_delete_tolerates_missing_file(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    (paths.backups_dir() / backup.filename).unlink()
    response = admin_client.post(reverse("console:backup_delete", args=[backup.pk]))
    assert response.status_code == 302
    assert not Backup.objects.filter(pk=backup.pk).exists()


@pytest.mark.django_db
def test_backup_delete_rejects_traversal_filename(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    backup = Backup.objects.create(filename="../outside.ostb", size=1)
    response = admin_client.post(reverse("console:backup_delete", args=[backup.pk]), follow=True)
    assert response.status_code == 200
    assert Backup.objects.filter(pk=backup.pk).exists()
    assert not AuditEvent.objects.filter(action="backup.deleted").exists()


@pytest.mark.django_db
def test_backup_delete_requires_post(admin_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    assert admin_client.get(reverse("console:backup_delete", args=[backup.pk])).status_code == 405


@pytest.mark.django_db
def test_backup_overview_reports_status(admin_client, settings, tmp_path, monkeypatch):
    from constance import config
    from django.utils import timezone

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_PASSWORD", raising=False)
    save_backup_password("a-long-backup-password")
    config.auto_backup_enabled = True
    create_backup(password="a-long-backup-password", note="auto:worker")
    create_backup(password="a-long-backup-password", note="manual")
    overview = backup_overview()
    assert overview["enabled"] is True
    assert overview["latest_auto"] is not None
    assert overview["next_auto_at"] > timezone.now()
    assert overview["total_count"] == 2
    assert overview["total_size"] > 0
    assert overview["disk_free"] > 0
    assert overview["password_source"] == "file"
    assert overview["directory"] == str(paths.backups_dir())

    response = admin_client.get(reverse("console:system"))
    assert response.status_code == 200
    assert response.context["backup_overview"]["total_count"] == 2
    body = response.content.decode()
    assert "备份状态" in body
    assert "页面密码文件" in body
    assert "a-long-backup-password" not in body


@pytest.mark.django_db
def test_backup_overview_env_password_source(settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "env-backup-password")
    save_backup_password("file-backup-password")
    assert backup_overview()["password_source"] == "env"
    assert get_backup_password() == "env-backup-password"


@pytest.mark.django_db
def test_restore_dry_run_does_not_change_state(proxy_user, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    before_count = Backup.objects.count()
    proxy_user.name = "renamed"
    proxy_user.save(update_fields=["name"])
    out = io.StringIO()
    call_command(
        "backup",
        "restore",
        str(paths.backups_dir() / backup.filename),
        "--password",
        "a-long-backup-password",
        "--dry-run",
        stdout=out,
    )
    output = out.getvalue()
    assert "Backup is valid" in output
    assert "Dry run complete" in output
    assert Backup.objects.count() == before_count
    assert Backup.objects.filter(note="pre-restore").count() == 0
    proxy_user.refresh_from_db()
    assert proxy_user.name == "renamed"


@pytest.mark.django_db
def test_restore_dry_run_rejects_bad_password(settings, tmp_path):
    from django.core.management.base import CommandError

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password")
    backup = Backup.objects.get()
    with pytest.raises(CommandError, match="Could not decrypt"):
        call_command(
            "backup",
            "restore",
            str(paths.backups_dir() / backup.filename),
            "--password",
            "wrong-password",
            "--dry-run",
            stdout=io.StringIO(),
        )


@pytest.mark.django_db(transaction=True)
def test_restore_creates_pre_restore_snapshot(proxy_user, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()
    result = restore_from_file(
        paths.backups_dir() / backup.filename,
        password="a-long-backup-password",
    )
    assert result["safety"].startswith("ostium-backup-")
    safety = Backup.objects.get(note="pre-restore")
    assert safety.filename == result["safety"]
    assert (paths.backups_dir() / safety.filename).is_file()
    assert AuditEvent.objects.filter(action="backup.restored", target=backup.filename).exists()


@pytest.mark.django_db(transaction=True)
def test_restore_aborts_when_snapshot_fails(proxy_user, settings, tmp_path, monkeypatch):
    import ostium.operations.backup as backup_module

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    create_backup(password="a-long-backup-password", note="manual")
    backup = Backup.objects.get()

    def explode(**kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(backup_module, "create_backup", explode)
    with pytest.raises(BackupError, match="pre-restore safety backup"):
        restore_from_file(paths.backups_dir() / backup.filename, password="a-long-backup-password")
    from ostium.proxy.models import ProxyUser

    assert ProxyUser.objects.filter(pk=proxy_user.pk).exists()
    assert AuditEvent.objects.filter(action="backup.failed", target="pre-restore").exists()
    assert not Backup.objects.filter(note="pre-restore").exists()


@pytest.mark.django_db
def test_api_backup_verify(api_client, settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    response = api_client.post("/api/v1/backups", {"password": "a-long-backup-password"}, format="json")
    assert response.status_code == 201
    backup_id = response.json()["id"]
    response = api_client.post(
        f"/api/v1/backups/{backup_id}/verify", {"password": "a-long-backup-password"}, format="json"
    )
    assert response.status_code == 200
    assert response.json()["valid"] is True
    assert AuditEvent.objects.filter(action="backup.verified").exists()

    response = api_client.post(f"/api/v1/backups/{backup_id}/verify", {"password": "wrong-password"}, format="json")
    assert response.status_code == 400
    assert AuditEvent.objects.filter(action="backup.verify_failed").exists()
