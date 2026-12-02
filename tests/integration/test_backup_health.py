"""Automatic backup verification, health state and CLI verify."""

from __future__ import annotations

import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ostium import paths
from ostium.operations.backup import (
    backup_health,
    backup_overview,
    create_backup,
)
from ostium.operations.models import Alert, AuditEvent, Backup


@pytest.mark.django_db
def test_backup_health_reports_unverified(settings, tmp_path, monkeypatch):
    from constance import config

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    health = backup_health()
    assert health["latest"] == backup
    assert health["path_exists"] is True
    assert health["verified_at"] is None
    assert health["needs_verify"] is True
    assert health["verify_ok"] is False


@pytest.mark.django_db
def test_worker_verifies_unverified_backup(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    Worker()._check_backup_health()
    assert AuditEvent.objects.filter(action="backup.verified", target=backup.filename).exists()
    assert not Alert.objects.filter(code="backup_verify_failed").exists()
    assert backup_health()["verified_recent"] is True


@pytest.mark.django_db
def test_worker_verifies_new_automatic_backup(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    config.auto_backup_enabled = True
    Worker()._maybe_backup()
    backup = Backup.objects.get(note="auto:worker")
    assert (paths.backups_dir() / backup.filename).is_file()
    assert AuditEvent.objects.filter(action="backup.created", target=backup.filename).exists()
    assert AuditEvent.objects.filter(action="backup.verified", target=backup.filename).exists()


@pytest.mark.django_db
def test_worker_alerts_when_backup_creation_fails(settings, tmp_path, monkeypatch):
    from constance import config

    import ostium.operations.backup as backup_module
    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    config.auto_backup_enabled = True
    monkeypatch.setattr(
        backup_module,
        "create_backup",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("disk full")),
    )
    Worker()._maybe_backup()
    assert AuditEvent.objects.filter(action="backup.failed").exists()
    assert Alert.objects.filter(code="backup_failed", level="critical").exists()


@pytest.mark.django_db
def test_worker_alerts_when_post_create_verification_fails(settings, tmp_path, monkeypatch):
    from constance import config

    import ostium.operations.backup as backup_module
    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    config.auto_backup_enabled = True
    monkeypatch.setattr(
        backup_module,
        "create_backup",
        lambda **kwargs: Backup.objects.create(filename="auto.ostb", note="auto:worker", size=1),
    )
    monkeypatch.setattr(
        backup_module,
        "verify_backup_file",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("checksum mismatch")),
    )
    Worker()._maybe_backup()
    assert AuditEvent.objects.filter(action="backup.verify_failed", target="auto.ostb").exists()
    assert Alert.objects.filter(code="backup_verify_failed", level="critical").exists()


@pytest.mark.django_db
def test_worker_resolves_backup_alerts_when_disabled(settings, tmp_path):
    from constance import config

    from ostium.engine.worker import Worker
    from ostium.operations.services import raise_alert

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = False
    for code in ("backup_stale", "backup_missing", "backup_verify_failed"):
        raise_alert(code=code, message="test", fingerprint=code)
    Worker()._check_backup_health()
    for code in ("backup_stale", "backup_missing", "backup_verify_failed"):
        assert Alert.objects.get(fingerprint=code).resolved_at is not None


@pytest.mark.django_db
def test_worker_backup_health_without_latest(settings, tmp_path):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    Worker()._check_backup_health()
    assert not Alert.objects.filter(code="backup_missing").exists()


@pytest.mark.django_db
def test_worker_alerts_when_latest_backup_file_missing(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    (paths.backups_dir() / backup.filename).unlink()
    Worker()._check_backup_health()
    alert = Alert.objects.get(code="backup_missing")
    assert alert.level == "critical"
    assert backup.filename in alert.message


@pytest.mark.django_db
def test_worker_alerts_when_latest_backup_is_stale(settings, tmp_path, monkeypatch):
    from datetime import timedelta

    from constance import config
    from django.utils import timezone

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    Backup.objects.filter(pk=backup.pk).update(created_at=timezone.now() - timedelta(hours=31))
    Worker()._check_backup_health()
    assert Alert.objects.filter(code="backup_stale", level="warning").exists()


@pytest.mark.django_db
def test_worker_alerts_on_recent_verification_failure(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    AuditEvent.objects.create(
        action="backup.verify_failed",
        target=backup.filename,
        detail={"error": "checksum mismatch"},
    )
    before = AuditEvent.objects.filter(action="backup.verify_failed").count()
    Worker()._check_backup_health()
    assert Alert.objects.filter(code="backup_verify_failed", level="critical").exists()
    assert AuditEvent.objects.filter(action="backup.verify_failed").count() == before


@pytest.mark.django_db
def test_backup_overview_includes_verification(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    config.auto_backup_enabled = True
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    create_backup(password="a-long-backup-password", note="auto:worker")
    Worker()._check_backup_health()
    overview = backup_overview()
    assert overview["latest_auto"] is not None
    assert overview["latest_auto_verified_at"] is not None
    assert overview["latest_auto_verify_ok"] is True
    assert overview["latest_auto_missing"] is False


@pytest.mark.django_db
def test_doctor_reports_missing_automatic_backup(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.operations.doctor import run_doctor

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    config.auto_backup_enabled = True
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    (paths.backups_dir() / backup.filename).unlink()
    checks = run_doctor(entrypoint={"configured": False})
    by_name = {check["name"]: check for check in checks}
    assert by_name["Automatic backups"]["status"] == "fail"
    assert by_name["Backup verification"]["status"] in {"warn", "fail"}


@pytest.mark.django_db
def test_backup_verify_command(settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    backup = create_backup(password="a-long-backup-password", note="manual")
    out = io.StringIO()
    call_command(
        "backup",
        "verify",
        str(paths.backups_dir() / backup.filename),
        "--password",
        "a-long-backup-password",
        stdout=out,
    )
    assert "Backup is valid" in out.getvalue()
    assert AuditEvent.objects.filter(action="backup.verified", target=backup.filename).exists()


@pytest.mark.django_db
def test_backup_verify_command_failure(settings, tmp_path):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    backup = create_backup(password="a-long-backup-password", note="manual")
    with pytest.raises(CommandError, match="Could not decrypt"):
        call_command(
            "backup",
            "verify",
            str(paths.backups_dir() / backup.filename),
            "--password",
            "wrong-password",
            stdout=io.StringIO(),
        )
    assert AuditEvent.objects.filter(action="backup.verify_failed", target=backup.filename).exists()
