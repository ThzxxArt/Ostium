"""Prometheus metrics and audit export."""

from __future__ import annotations

import io
import json
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ostium.operations.models import AuditEvent
from ostium.operations.services import record_audit


@pytest.mark.django_db
def test_metrics_include_backup_entrypoint_and_certificates(admin_client, settings, tmp_path, certificate):
    from django.utils import timezone

    from ostium.operations.backup import create_backup, save_backup_password
    from ostium.proxy.services import create_proxy_user

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    save_backup_password("a-long-backup-password")
    create_backup(password="a-long-backup-password", note="auto:worker")
    record_audit(action="backup.verified", target="metrics-test")
    create_proxy_user("soon", expires_at=timezone.now() + timedelta(days=3))

    response = admin_client.get("/metrics")
    body = response.content.decode()
    assert response.status_code == 200
    assert "ostium_backup_last_created_timestamp" in body
    assert "ostium_backup_last_verified_timestamp" in body
    assert "ostium_backup_verify_ok 0" in body
    assert "ostium_backup_total_bytes" in body
    assert "ostium_entrypoint_configured 0" in body
    assert "ostium_entrypoint_ok 1" in body
    assert f'ostium_certificate_expires_seconds{{domain="{certificate.domain}"}}' in body
    assert "ostium_users_expiring_7d 1" in body


@pytest.mark.django_db
def test_backup_copy_metric_requires_configuration(admin_client, monkeypatch):
    monkeypatch.delenv("OSTIUM_BACKUP_COPY_COMMAND", raising=False)
    AuditEvent.objects.create(action="backup.copied", target="historical.ostb")
    body = admin_client.get("/metrics").content.decode()
    assert "ostium_backup_copy_configured 0.0" in body
    assert "ostium_backup_copy_ok 0.0" in body


@pytest.mark.django_db
def test_audit_console_csv_export(admin_client, admin_user):
    AuditEvent.objects.create(actor=admin_user, action="user.created", target="alice", detail={"x": 1})
    response = admin_client.get("/audit/?download=csv")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert "attachment;" in response["Content-Disposition"]
    body = response.content.decode()
    assert "user.created" in body
    assert "alice" in body
    assert AuditEvent.objects.filter(action="audit.exported", detail__format="csv").exists()


@pytest.mark.django_db
def test_audit_console_json_export_filters(admin_client, admin_user):
    AuditEvent.objects.create(actor=admin_user, action="user.created", target="alice")
    AuditEvent.objects.create(actor=admin_user, action="backup.created", target="b.ostb")
    response = admin_client.get("/audit/?download=json&action=user")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/json")
    payload = json.loads(response.content)
    assert len(payload) == 1
    assert payload[0]["action"] == "user.created"


@pytest.mark.django_db
def test_audit_cli_export_to_file(admin_user, tmp_path):
    AuditEvent.objects.create(actor=admin_user, action="user.created", target="alice")
    output = tmp_path / "audit.json"
    call_command("audit", "export", "--format", "json", "--output", str(output), stdout=io.StringIO())
    assert output.is_file()
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload[0]["action"] == "user.created"
    assert AuditEvent.objects.filter(action="audit.exported", detail__source="cli").exists()


@pytest.mark.django_db
def test_audit_cli_rejects_bad_since():
    with pytest.raises(CommandError):
        call_command("audit", "export", "--since", "not-a-date", stdout=io.StringIO())
