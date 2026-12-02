"""Webhook test action and delivery audit."""

from __future__ import annotations

import pytest

from ostium.operations.models import Alert, AuditEvent
from ostium.operations.services import raise_alert
from ostium.operations.webhook import notify_alert


@pytest.mark.django_db
def test_settings_test_webhook_success(admin_client, monkeypatch):
    from constance import config

    config.webhook_url = "https://hooks.example.com/alert"
    config.webhook_secret = "secret"
    monkeypatch.setattr("ostium.operations.webhook.test_webhook", lambda url, secret: True)
    response = admin_client.post("/settings/", {"action": "test_webhook"}, follow=True)
    assert response.status_code == 200
    assert "测试 Webhook 已发送成功" in response.content.decode()
    assert AuditEvent.objects.filter(action="webhook.tested", detail__delivered=True).exists()


@pytest.mark.django_db
def test_settings_test_webhook_failure(admin_client, monkeypatch):
    from constance import config

    config.webhook_url = "https://hooks.example.com/alert"
    config.webhook_secret = "secret"
    monkeypatch.setattr("ostium.operations.webhook.test_webhook", lambda url, secret: False)
    response = admin_client.post("/settings/", {"action": "test_webhook"}, follow=True)
    assert response.status_code == 200
    assert "测试 Webhook 发送失败" in response.content.decode()
    assert AuditEvent.objects.filter(action="webhook.tested", detail__delivered=False).exists()


@pytest.mark.django_db
def test_settings_test_webhook_requires_config(admin_client):
    from constance import config

    config.webhook_url = ""
    config.webhook_secret = ""
    response = admin_client.post("/settings/", {"action": "test_webhook"}, follow=True)
    assert response.status_code == 200
    assert "请先保存 Webhook" in response.content.decode()


@pytest.mark.django_db
def test_notify_alert_records_failure(monkeypatch):
    from constance import config

    config.webhook_url = "https://hooks.example.com/alert"
    config.webhook_secret = "secret"
    monkeypatch.setattr("ostium.operations.webhook.deliver_webhook", lambda *args, **kwargs: False)
    alert = raise_alert(code="test_failed", message="test", fingerprint="test_failed")
    notify_alert(alert, background=False)
    assert AuditEvent.objects.filter(action="webhook.failed", target="test_failed").exists()


@pytest.mark.django_db
def test_notify_alert_records_delivery(monkeypatch):
    from constance import config

    config.webhook_url = "https://hooks.example.com/alert"
    config.webhook_secret = "secret"
    monkeypatch.setattr("ostium.operations.webhook.deliver_webhook", lambda *args, **kwargs: True)
    alert = raise_alert(code="test_alert", message="test", fingerprint="test_alert")
    notify_alert(alert, background=False)
    assert AuditEvent.objects.filter(action="webhook.sent", target="test_alert").exists()
    assert Alert.objects.filter(code="test_alert").exists()
