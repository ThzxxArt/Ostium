"""Email alert delivery and test action."""

from __future__ import annotations

import pytest
from django.core import mail

from ostium.operations.email_alerts import send_alert_email, send_test_email
from ostium.operations.models import AuditEvent
from ostium.operations.services import raise_alert
from ostium.operations.webhook import notify_alert


@pytest.fixture
def email_config(settings):
    from constance import config

    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    config.email_enabled = True
    config.alert_email_to = "alerts@example.com, ops@example.com"
    return config


@pytest.mark.django_db
def test_send_alert_email(email_config):
    alert = raise_alert(code="test_email", message="something happened", fingerprint="test_email")
    assert send_alert_email(alert) is True
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["alerts@example.com", "ops@example.com"]
    assert AuditEvent.objects.filter(action="email.sent", target="test_email").exists()


@pytest.mark.django_db
def test_send_alert_email_failure(email_config, monkeypatch):
    import ostium.operations.email_alerts as email_module

    alert = raise_alert(code="test_email_fail", message="x", fingerprint="test_email_fail")
    monkeypatch.setattr(email_module, "send_mail", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("smtp down")))
    assert send_alert_email(alert) is False
    assert AuditEvent.objects.filter(action="email.failed", target="test_email_fail").exists()


@pytest.mark.django_db
def test_notify_alert_sends_email_without_webhook(email_config):
    from constance import config

    config.webhook_url = ""
    config.webhook_secret = ""
    alert = raise_alert(code="email_only", message="x", fingerprint="email_only")
    notify_alert(alert, background=False)
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_settings_test_email(admin_client, email_config):
    response = admin_client.post("/settings/", {"action": "test_email"}, follow=True)
    assert response.status_code == 200
    assert "测试邮件已发送" in response.content.decode()
    assert len(mail.outbox) == 1
    assert AuditEvent.objects.filter(action="email.tested", detail__delivered=True).exists()


@pytest.mark.django_db
def test_send_alert_email_disabled(settings):
    from constance import config

    config.email_enabled = False
    config.alert_email_to = "alerts@example.com"
    alert = raise_alert(code="disabled_email", message="x", fingerprint="disabled_email")
    assert send_alert_email(alert) is False
    assert not mail.outbox


@pytest.mark.django_db
def test_settings_test_email_failure(admin_client, email_config, monkeypatch):
    import ostium.operations.email_alerts as email_module

    monkeypatch.setattr(email_module, "send_mail", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("smtp down")))
    response = admin_client.post("/settings/", {"action": "test_email"}, follow=True)
    assert response.status_code == 200
    assert "测试邮件发送失败" in response.content.decode()
    assert AuditEvent.objects.filter(action="email.tested", detail__delivered=False).exists()


@pytest.mark.django_db
def test_send_test_email_requires_config(settings):
    from constance import config

    from ostium.operations.email_alerts import EmailError

    config.email_enabled = False
    config.alert_email_to = ""
    with pytest.raises(EmailError):
        send_test_email()
