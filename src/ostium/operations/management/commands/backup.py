"""Encrypted backup creation and restore."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ostium.operations.backup import (
    backup_copy_command,
    create_backup,
    get_backup_password,
    restore_from_file,
    run_backup_copy,
    verify_backup_file,
)
from ostium.operations.models import Backup


class Command(BaseCommand):
    help = "Create, list and restore encrypted Ostium backups."

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="subcommand", required=True)
        create = sub.add_parser("create", help="Create a backup.")
        create.add_argument("--password", default="")
        create.add_argument("--note", default="")
        sub.add_parser("list", help="List backups.")
        verify = sub.add_parser("verify", help="Verify a backup file without changing state.")
        verify.add_argument("path")
        verify.add_argument("--password", default="")
        copy = sub.add_parser("copy", help="Copy a backup using OSTIUM_BACKUP_COPY_COMMAND.")
        copy.add_argument("path")
        restore = sub.add_parser("restore", help="Restore a backup file (offline recommended).")
        restore.add_argument("path")
        restore.add_argument("--password", default="")
        restore.add_argument("--dry-run", action="store_true", help="Validate and inspect without changing state.")

    def handle(self, *args, **options):
        getattr(self, f"_{options['subcommand']}")(options)

    def _create(self, options):
        options["password"] = options["password"] or get_backup_password()
        if not options["password"]:
            raise CommandError(
                "Provide --password, set OSTIUM_BACKUP_PASSWORD, or configure the backup password in Settings."
            )
        try:
            backup = create_backup(password=options["password"], note=options["note"])
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        from ostium.operations.services import record_audit

        record_audit(
            action="backup.created",
            target=backup.filename,
            detail={"note": options["note"], "size": backup.size},
        )
        self.stdout.write(self.style.SUCCESS(f"Created {backup.filename} ({backup.size} bytes)."))

    def _list(self, options):
        for backup in Backup.objects.all():
            self.stdout.write(
                f"{backup.filename:46} {backup.size:12}  {backup.created_at:%Y-%m-%d %H:%M}  {backup.note}"
            )

    def _copy(self, options):
        if not backup_copy_command():
            raise CommandError("OSTIUM_BACKUP_COPY_COMMAND is not configured.")
        result = run_backup_copy(Path(options["path"]))
        if not result.ok:
            raise CommandError(result.detail)
        self.stdout.write(self.style.SUCCESS(result.detail))

    def _verify(self, options):
        path = Path(options["path"])
        options["password"] = options["password"] or get_backup_password()
        if not options["password"]:
            raise CommandError(
                "Provide --password, set OSTIUM_BACKUP_PASSWORD, or configure the backup password in Settings."
            )
        from ostium.operations.services import record_audit

        try:
            verification = verify_backup_file(path, password=options["password"])
        except Exception as exc:
            record_audit(
                action="backup.verify_failed",
                target=path.name[:200],
                detail={"source": "cli", "error": str(exc)[:500]},
            )
            raise CommandError(str(exc)) from exc
        record_audit(
            action="backup.verified",
            target=path.name[:200],
            detail={
                "source": "cli",
                "version": verification["version"],
                "certs": verification["certs"],
                "has_runtime_config": verification["has_runtime_config"],
            },
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Backup is valid: "
                f"version={verification['version']} created={verification['created_at']} "
                f"certs={verification['certs']} "
                f"runtime_config={'yes' if verification['has_runtime_config'] else 'no'} "
                f"database_sha256={verification['database_sha256']}"
            )
        )

    def _restore(self, options):
        path = Path(options["path"])
        if not path.is_file():
            raise CommandError(f"Backup file not found: {path}")
        options["password"] = options["password"] or get_backup_password()
        if not options["password"]:
            raise CommandError(
                "Provide --password, set OSTIUM_BACKUP_PASSWORD, or configure the backup password in Settings."
            )
        if options["dry_run"]:
            try:
                verification = verify_backup_file(path, password=options["password"])
            except Exception as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(
                self.style.SUCCESS(
                    "Backup is valid: "
                    f"version={verification['version']} created={verification['created_at']} "
                    f"certs={verification['certs']} "
                    f"runtime_config={'yes' if verification['has_runtime_config'] else 'no'} "
                    f"database_sha256={verification['database_sha256']}"
                )
            )
            self.stdout.write("Dry run complete; no database, certificate or runtime files were changed.")
            return

        self.stdout.write(self.style.WARNING("Restoring replaces the current database and certificate files."))
        try:
            result = restore_from_file(path, password=options["password"])
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Created pre-restore safety backup: {result['safety']}")
        self.stdout.write(
            self.style.SUCCESS("Restore complete. Restart ostium-worker to apply the restored configuration.")
        )
