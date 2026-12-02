"""Certificate renewal status, doctor and entrypoint expiry alerts."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from ostium.operations import certificate_status as status_module
from ostium.operations.certificate_status import certbot_timer_status, certificate_status
from ostium.operations.models import Alert, AuditEvent


def test_certbot_timer_active(monkeypatch):
    monkeypatch.setattr(status_module.shutil, "which", lambda name: "/bin/systemctl")
    monkeypatch.setattr(
        status_module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="active\n", stderr=""),
    )
    status = certbot_timer_status()
    assert status["available"] is True
    assert status["active"] is True


def test_certbot_timer_inactive(monkeypatch):
    monkeypatch.setattr(status_module.shutil, "which", lambda name: "/bin/systemctl")
    monkeypatch.setattr(
        status_module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=3, stdout="inactive\n", stderr=""),
    )
    status = certbot_timer_status()
    assert status["available"] is True
    assert status["active"] is False


def test_certbot_timer_unavailable(monkeypatch):
    monkeypatch.setattr(status_module.shutil, "which", lambda name: None)
    status = certbot_timer_status()
    assert status["available"] is False
    assert status["active"] is None


@pytest.mark.django_db
def test_certificate_status_inventory(monkeypatch, certificate):
    monkeypatch.setattr(
        status_module, "certbot_timer_status", lambda: {"available": True, "active": True, "detail": "ok"}
    )
    monkeypatch.setattr(
        "ostium.operations.entrypoint.entrypoint_status",
        lambda **kwargs: {
            "configured": True,
            "ok": True,
            "local": {"cert_days": 55},
        },
    )
    status = certificate_status()
    assert status["certbot"]["active"] is True
    assert status["entrypoint"]["cert_days"] == 55
    assert status["inventory"]["total"] == 1


@pytest.mark.django_db
def test_cert_status_command(monkeypatch):
    payload = {
        "certbot": {"available": True, "active": True, "detail": "certbot.timer is active."},
        "entrypoint": {"configured": True, "ok": True, "cert_days": 55},
        "inventory": {"total": 1, "expiring_30d": 0, "expired": 0},
    }
    monkeypatch.setattr("ostium.operations.management.commands.cert.certificate_status", lambda: payload)
    out = io.StringIO()
    call_command("cert", "status", "--json", stdout=out)
    assert json.loads(out.getvalue())["entrypoint"]["cert_days"] == 55


@pytest.mark.django_db
def test_doctor_certbot_timer_warning(monkeypatch):
    from ostium.operations.doctor import run_doctor

    monkeypatch.setattr(
        "ostium.operations.certificate_status.certbot_timer_status",
        lambda: {"available": True, "active": False, "detail": "certbot.timer is inactive."},
    )
    checks = run_doctor(entrypoint={"configured": False})
    by_name = {check["name"]: check for check in checks}
    assert by_name["Certbot timer"]["status"] == "warn"


@pytest.mark.django_db
def test_worker_alerts_for_entrypoint_certificate_expiry(monkeypatch):
    from ostium.engine.worker import Worker

    monkeypatch.setattr(
        "ostium.operations.entrypoint.entrypoint_status",
        lambda **kwargs: {
            "configured": True,
            "ok": True,
            "local": {"cert_days": 10},
            "public": {"ok": True},
        },
    )
    worker = Worker()
    worker._check_entrypoint()
    assert Alert.objects.filter(code="entrypoint_certificate_expiring", level="warning").exists()

    monkeypatch.setattr(
        "ostium.operations.entrypoint.entrypoint_status",
        lambda **kwargs: {
            "configured": True,
            "ok": True,
            "local": {"cert_days": 90},
            "public": {"ok": True},
        },
    )
    worker._check_entrypoint()
    assert Alert.objects.get(code="entrypoint_certificate_expiring").resolved_at is not None


@pytest.mark.django_db
def test_cert_renew_requires_root(monkeypatch):
    monkeypatch.setattr("ostium.operations.management.commands.cert.os.geteuid", lambda: 1000)
    with pytest.raises(Exception, match="root"):
        call_command("cert", "renew", stdout=io.StringIO())


@pytest.mark.django_db
def test_cert_renew_dry_run(monkeypatch):
    import ostium.operations.management.commands.cert as cert_module

    calls = []
    monkeypatch.setattr(cert_module.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cert_module.shutil, "which", lambda name: "/usr/bin/certbot")
    monkeypatch.setattr(
        cert_module.subprocess,
        "run",
        lambda argv, **kwargs: calls.append(argv) or SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    out = io.StringIO()
    call_command("cert", "renew", "--dry-run", stdout=out)
    assert "--dry-run" in calls[0]
    assert "certbot renew completed" in out.getvalue()
    assert AuditEvent.objects.filter(action="certificate.renewed", detail__dry_run=True).exists()


@pytest.mark.django_db
def test_cert_renew_syncs_after_success(monkeypatch):
    import ostium.operations.management.commands.cert as cert_module

    monkeypatch.setattr(cert_module.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cert_module.shutil, "which", lambda name: "/usr/bin/certbot")
    monkeypatch.setattr(
        cert_module.subprocess,
        "run",
        lambda argv, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    monkeypatch.setattr(cert_module, "sync_directory", lambda path: [])
    out = io.StringIO()
    call_command("cert", "renew", stdout=out)
    assert "Synced 0 certificate(s)" in out.getvalue()
    assert AuditEvent.objects.filter(action="certificate.renewed", detail__dry_run=False).exists()


@pytest.mark.django_db
def test_cert_renew_failure(monkeypatch):
    import ostium.operations.management.commands.cert as cert_module

    monkeypatch.setattr(cert_module.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cert_module.shutil, "which", lambda name: "/usr/bin/certbot")
    monkeypatch.setattr(
        cert_module.subprocess,
        "run",
        lambda argv, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="renew failed\n"),
    )
    with pytest.raises(Exception, match="renew failed"):
        call_command("cert", "renew", stdout=io.StringIO())


@pytest.mark.django_db
def test_certificates_page_shows_status(admin_client, monkeypatch):
    monkeypatch.setattr(
        "ostium.operations.console_views.certificate_status",
        lambda: {
            "certbot": {"available": True, "active": True, "detail": "certbot.timer is active."},
            "entrypoint": {"configured": True, "ok": True, "cert_days": 55},
            "inventory": {"total": 0, "expiring_30d": 0, "expired": 0},
        },
    )
    response = admin_client.get("/certificates/")
    assert response.status_code == 200
    assert "certbot.timer 活跃" in response.content.decode()
    assert "55 天后到期" in response.content.decode()
