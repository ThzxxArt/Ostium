"""Offsite backup copy hook and status."""

from __future__ import annotations

import io
import subprocess
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ostium import paths
from ostium.operations import backup as backup_module
from ostium.operations.backup import (
    CopyResult,
    backup_copy_status,
    backup_overview,
    create_backup,
    run_backup_copy,
)
from ostium.operations.models import Alert, AuditEvent, Backup


@pytest.mark.django_db
def test_run_backup_copy_replaces_placeholder(tmp_path, monkeypatch):
    source = tmp_path / "ostium-backup.ostb"
    source.write_bytes(b"encrypted")
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return SimpleNamespace(returncode=0)

    monkeypatch.setenv(
        "OSTIUM_BACKUP_COPY_COMMAND",
        "rclone copy {file} remote:ostium-backups --immutable",
    )
    monkeypatch.setattr(backup_module.subprocess, "run", fake_run)
    result = run_backup_copy(source)
    assert result.ok is True
    assert captured["argv"] == [
        "rclone",
        "copy",
        str(source),
        "remote:ostium-backups",
        "--immutable",
    ]
    assert captured["kwargs"]["timeout"] == backup_module.BACKUP_COPY_TIMEOUT
    assert captured["kwargs"]["check"] is False
    assert AuditEvent.objects.filter(action="backup.copied", target=source.name).exists()


@pytest.mark.django_db
def test_run_backup_copy_appends_path(tmp_path, monkeypatch):
    source = tmp_path / "backup.ostb"
    source.write_bytes(b"encrypted")
    captured = {}
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true")

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(backup_module.subprocess, "run", fake_run)
    run_backup_copy(source)
    assert captured["argv"] == ["/bin/true", str(source)]


@pytest.mark.django_db
def test_run_backup_copy_not_configured(tmp_path, monkeypatch):
    source = tmp_path / "backup.ostb"
    source.write_bytes(b"encrypted")
    monkeypatch.delenv("OSTIUM_BACKUP_COPY_COMMAND", raising=False)
    result = run_backup_copy(source)
    assert result.configured is False
    assert result.ok is False
    assert not AuditEvent.objects.filter(action__startswith="backup.copy").exists()


@pytest.mark.django_db
def test_run_backup_copy_failure(tmp_path, monkeypatch):
    source = tmp_path / "backup.ostb"
    source.write_bytes(b"encrypted")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/false")
    monkeypatch.setattr(
        backup_module.subprocess,
        "run",
        lambda argv, **kwargs: SimpleNamespace(returncode=1),
    )
    result = run_backup_copy(source)
    assert result.ok is False
    assert result.returncode == 1
    assert AuditEvent.objects.filter(action="backup.copy_failed", target=source.name).exists()


@pytest.mark.django_db
def test_run_backup_copy_timeout(tmp_path, monkeypatch):
    source = tmp_path / "backup.ostb"
    source.write_bytes(b"encrypted")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true")
    monkeypatch.setattr(
        backup_module.subprocess,
        "run",
        lambda argv, **kwargs: (_ for _ in ()).throw(subprocess.TimeoutExpired(argv, 1)),
    )
    result = run_backup_copy(source)
    assert result.ok is False
    assert "timed out" in result.detail
    assert AuditEvent.objects.filter(action="backup.copy_failed").exists()


@pytest.mark.django_db
def test_run_backup_copy_oserror(tmp_path, monkeypatch):
    source = tmp_path / "backup.ostb"
    source.write_bytes(b"encrypted")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "missing-command")
    monkeypatch.setattr(
        backup_module.subprocess,
        "run",
        lambda argv, **kwargs: (_ for _ in ()).throw(OSError("not found")),
    )
    result = run_backup_copy(source)
    assert result.ok is False
    assert "Could not start" in result.detail


@pytest.mark.django_db
def test_run_backup_copy_bad_command(tmp_path, monkeypatch):
    source = tmp_path / "backup.ostb"
    source.write_bytes(b"encrypted")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "'unterminated")
    result = run_backup_copy(source)
    assert result.ok is False
    assert "cannot be parsed" in result.detail
    assert AuditEvent.objects.filter(action="backup.copy_failed").exists()


@pytest.mark.django_db
def test_run_backup_copy_missing_file(tmp_path, monkeypatch):
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true")
    result = run_backup_copy(tmp_path / "missing.ostb")
    assert result.ok is False
    assert "missing" in result.detail


@pytest.mark.django_db
def test_worker_copies_after_automatic_backup(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    config.auto_backup_enabled = True
    Worker()._maybe_backup()
    backup = Backup.objects.get(note="auto:worker")
    assert AuditEvent.objects.filter(action="backup.copied", target=backup.filename).exists()
    assert not Alert.objects.filter(code="backup_copy_failed").exists()


@pytest.mark.django_db
def test_worker_alerts_when_copy_fails(settings, tmp_path, monkeypatch):
    from constance import config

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
        lambda *args, **kwargs: {"version": "0.2.18", "certs": 0},
    )
    monkeypatch.setattr(
        backup_module,
        "run_backup_copy",
        lambda *args, **kwargs: CopyResult(True, False, "offsite failed"),
    )
    Worker()._maybe_backup()
    assert Alert.objects.filter(code="backup_copy_failed", level="warning").exists()


@pytest.mark.django_db
def test_worker_retries_failed_copy_and_resolves(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker
    from ostium.operations.services import raise_alert

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    config.auto_backup_enabled = True
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    AuditEvent.objects.create(action="backup.copy_failed", target=backup.filename, detail={"error": "old"})
    raise_alert(code="backup_copy_failed", message="old", fingerprint="backup_copy_failed")
    worker = Worker()
    worker._check_backup_copy()
    assert AuditEvent.objects.filter(action="backup.copied", target=backup.filename).exists()
    assert Alert.objects.get(fingerprint="backup_copy_failed").resolved_at is not None
    assert worker.next_copy_retry == 0


@pytest.mark.django_db
def test_worker_copy_retry_backoff(settings, tmp_path, monkeypatch):
    from constance import config

    from ostium.engine.worker import Worker

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_PASSWORD", "a-long-backup-password")
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    config.auto_backup_enabled = True
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    AuditEvent.objects.create(action="backup.copy_failed", target=backup.filename, detail={"error": "old"})
    calls = []
    monkeypatch.setattr(
        backup_module,
        "run_backup_copy",
        lambda *args, **kwargs: calls.append(args) or CopyResult(True, False, "still failing"),
    )
    worker = Worker()
    worker._check_backup_copy()
    assert len(calls) == 1
    assert worker.next_copy_retry > 0
    worker._check_backup_copy()
    assert len(calls) == 1
    assert Alert.objects.filter(code="backup_copy_failed").exists()


@pytest.mark.django_db
def test_console_backup_copy_action(admin_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    backup = create_backup(password="a-long-backup-password", note="manual")
    response = admin_client.post(f"/system/backups/{backup.pk}/copy/")
    assert response.status_code == 302
    assert AuditEvent.objects.filter(action="backup.copied", target=backup.filename).exists()


@pytest.mark.django_db
def test_api_backup_copy_action(api_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    backup = create_backup(password="a-long-backup-password", note="manual")
    response = api_client.post(f"/api/v1/backups/{backup.id}/copy")
    assert response.status_code == 200
    assert AuditEvent.objects.filter(action="backup.copied", target=backup.filename).exists()


@pytest.mark.django_db
def test_api_backup_copy_requires_configuration(api_client, settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_COPY_COMMAND", raising=False)
    backup = create_backup(password="a-long-backup-password", note="manual")
    response = api_client.post(f"/api/v1/backups/{backup.id}/copy")
    assert response.status_code == 400


@pytest.mark.django_db
def test_backup_overview_reports_copy_status(settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    backup = create_backup(password="a-long-backup-password", note="auto:worker")
    AuditEvent.objects.create(action="backup.copied", target=backup.filename, detail={"duration_ms": 5})
    overview = backup_overview()
    assert overview["copy_configured"] is True
    assert overview["copy_last_ok"] is True
    assert overview["copy_last_failed"] is False
    assert overview["copy_last_at"] is not None


@pytest.mark.django_db
def test_backup_copy_status_failed(settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    AuditEvent.objects.create(action="backup.copy_failed", target="x.ostb", detail={"error": "nope"})
    status = backup_copy_status()
    assert status["configured"] is True
    assert status["last_failed"] is True
    assert status["last_ok"] is False


@pytest.mark.django_db
def test_doctor_offsite_copy_checks(settings, tmp_path, monkeypatch):
    from ostium.operations.doctor import run_doctor

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_COPY_COMMAND", raising=False)
    checks = run_doctor(entrypoint={"configured": False})
    by_name = {check["name"]: check for check in checks}
    assert by_name["Offsite copy"]["status"] == "warn"

    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    AuditEvent.objects.create(action="backup.copied", target="x.ostb")
    checks = run_doctor(entrypoint={"configured": False})
    by_name = {check["name"]: check for check in checks}
    assert by_name["Offsite copy"]["status"] == "pass"


@pytest.mark.django_db
def test_backup_copy_command(settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.setenv("OSTIUM_BACKUP_COPY_COMMAND", "/bin/true {file}")
    backup = create_backup(password="a-long-backup-password", note="manual")
    out = io.StringIO()
    call_command("backup", "copy", str(paths.backups_dir() / backup.filename), stdout=out)
    assert "Offsite copy completed" in out.getvalue()
    assert AuditEvent.objects.filter(action="backup.copied", target=backup.filename).exists()


@pytest.mark.django_db
def test_backup_copy_command_requires_configuration(settings, tmp_path, monkeypatch):
    settings.OSTIUM_DATA_DIR = str(tmp_path)
    monkeypatch.delenv("OSTIUM_BACKUP_COPY_COMMAND", raising=False)
    backup = create_backup(password="a-long-backup-password", note="manual")
    with pytest.raises(CommandError):
        call_command(
            "backup",
            "copy",
            str(paths.backups_dir() / backup.filename),
            stdout=io.StringIO(),
        )
