"""API parity for user export and traffic."""

from __future__ import annotations

import json
from datetime import date

import pytest

from ostium.operations.models import AuditEvent
from ostium.proxy.models import TrafficDaily
from ostium.proxy.services import create_proxy_user


@pytest.mark.django_db
def test_api_user_export(api_client):
    create_proxy_user("alice")
    disabled, _ = create_proxy_user("disabled")
    disabled.disable()
    response = api_client.get("/api/v1/users/export?fmt=json&status=disabled")
    assert response.status_code == 200
    payload = json.loads(response.content)
    assert [row["name"] for row in payload] == ["disabled"]
    assert AuditEvent.objects.filter(action="user.exported", detail__source="api").exists()


@pytest.mark.django_db
def test_api_user_export_bad_format(api_client):
    assert api_client.get("/api/v1/users/export?fmt=yaml").status_code == 400


@pytest.mark.django_db
def test_api_user_traffic(api_client):
    user, _ = create_proxy_user("alice")
    TrafficDaily.objects.create(user=user, day=date.today(), uplink=10, downlink=20)
    response = api_client.get(f"/api/v1/users/{user.id}/traffic?days=7")
    assert response.status_code == 200
    payload = response.json()
    assert payload["user"] == "alice"
    assert payload["rows"][-1]["total"] == 30
    assert AuditEvent.objects.filter(action="user.traffic_exported", detail__source="api").exists()
