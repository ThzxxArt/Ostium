"""Bulk user operations across console, API and CLI."""

from __future__ import annotations

import io

import pytest
from django.core.management import call_command

from ostium.operations.models import AuditEvent
from ostium.proxy.models import ProxyUser
from ostium.proxy.services import create_proxy_user


@pytest.mark.django_db
def test_console_users_bulk_ui(admin_client, proxy_user):
    response = admin_client.get("/users/")
    body = response.content.decode()
    assert "批量操作" in body
    assert 'name="user_ids"' in body


@pytest.mark.django_db
def test_console_bulk_disable_and_audit(admin_client):
    alice, _ = create_proxy_user("alice")
    bob, _ = create_proxy_user("bob")
    response = admin_client.post(
        "/users/bulk/",
        {"action": "disable", "user_ids": [str(alice.pk), str(bob.pk)], "status": "all", "q": "a"},
    )
    assert response.status_code == 302
    assert "status=all" in response.url
    alice.refresh_from_db()
    bob.refresh_from_db()
    assert alice.enabled is False
    assert bob.enabled is False
    assert AuditEvent.objects.filter(action="user.bulk", detail__source="console", detail__action="disable").exists()
    assert AuditEvent.objects.filter(action="user.disabled", target="alice").exists()


@pytest.mark.django_db
def test_console_bulk_requires_selection_and_rejects_unknown(admin_client):
    response = admin_client.post("/users/bulk/", {"action": "disable"}, follow=True)
    assert response.status_code == 200
    assert "请先勾选至少一个用户" in response.content.decode()
    response = admin_client.post("/users/bulk/", {"action": "nope", "user_ids": ["x"]}, follow=True)
    assert response.status_code == 200
    assert "未知的批量操作" in response.content.decode()


@pytest.mark.django_db
def test_console_bulk_reset_and_rotate(admin_client):
    user, _ = create_proxy_user("carol", quota_bytes=100)
    user.used_bytes = 100
    user.disable(ProxyUser.DisabledReason.QUOTA_EXCEEDED)
    old_uuid = user.uuid
    old_token = user.reveal_subscription_token()
    admin_client.post("/users/bulk/", {"action": "reset-usage", "user_ids": [str(user.pk)]})
    user.refresh_from_db()
    assert user.enabled is True
    assert user.used_bytes == 0
    admin_client.post("/users/bulk/", {"action": "rotate-subscription", "user_ids": [str(user.pk)]})
    user.refresh_from_db()
    assert user.reveal_subscription_token() != old_token
    admin_client.post("/users/bulk/", {"action": "rotate-credentials", "user_ids": [str(user.pk)]})
    user.refresh_from_db()
    assert user.uuid != old_uuid


@pytest.mark.django_db
def test_console_bulk_delete(admin_client):
    user, _ = create_proxy_user("dave")
    admin_client.post("/users/bulk/", {"action": "delete", "user_ids": [str(user.pk)]})
    assert not ProxyUser.objects.filter(pk=user.pk).exists()
    assert AuditEvent.objects.filter(action="user.bulk", detail__action="delete").exists()


@pytest.mark.django_db
def test_api_bulk_actions_and_dry_run(api_client):
    alice, _ = create_proxy_user("alice")
    bob, _ = create_proxy_user("bob")
    response = api_client.post(
        "/api/v1/users/bulk",
        {"action": "disable", "ids": [str(alice.pk)], "dry_run": True},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["count"] == 1
    alice.refresh_from_db()
    assert alice.enabled is True

    response = api_client.post(
        "/api/v1/users/bulk",
        {"action": "disable", "ids": [str(alice.pk), "missing"]},
        format="json",
    )
    assert response.status_code == 400

    missing_id = "00000000-0000-0000-0000-000000000000"
    response = api_client.post(
        "/api/v1/users/bulk",
        {"action": "disable", "ids": [str(alice.pk), missing_id]},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["missing"] == [missing_id]
    alice.refresh_from_db()
    bob.refresh_from_db()
    assert alice.enabled is False
    assert bob.enabled is True

    response = api_client.post("/api/v1/users/bulk", {"action": "nope", "ids": [str(bob.pk)]}, format="json")
    assert response.status_code == 400
    response = api_client.post("/api/v1/users/bulk", {"action": "enable", "ids": []}, format="json")
    assert response.status_code == 400
    response = api_client.post("/api/v1/users/bulk", "not-an-object", format="json")
    assert response.status_code == 400

    response = api_client.post("/api/v1/users/bulk", {"action": "delete", "ids": [str(bob.pk)]}, format="json")
    assert response.status_code == 200
    assert not ProxyUser.objects.filter(pk=bob.pk).exists()
    assert AuditEvent.objects.filter(action="user.bulk", detail__source="api").exists()


@pytest.mark.django_db
def test_cli_bulk_rotates_and_resets():
    user, _ = create_proxy_user("erin")
    old_token = user.reveal_subscription_token()
    old_uuid = user.uuid
    call_command("user", "bulk", "--status", "all", "--rotate-subscription", stdout=io.StringIO())
    user.refresh_from_db()
    assert user.reveal_subscription_token() != old_token
    call_command("user", "bulk", "--status", "all", "--rotate-credentials", stdout=io.StringIO())
    user.refresh_from_db()
    assert user.uuid != old_uuid
    call_command("user", "bulk", "--status", "all", "--reset-usage", stdout=io.StringIO())
    user.refresh_from_db()
    assert user.used_bytes == 0
