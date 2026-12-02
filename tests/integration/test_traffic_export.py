"""Traffic summary CLI and per-user traffic export."""

from __future__ import annotations

import io
import json
from datetime import date, timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ostium.operations.models import AuditEvent
from ostium.proxy.models import InboundTrafficDaily, TrafficDaily
from ostium.proxy.services import create_proxy_user


@pytest.mark.django_db
def test_stats_command_json():
    user, _ = create_proxy_user("alice")
    TrafficDaily.objects.create(user=user, day=date.today(), uplink=100, downlink=200)
    InboundTrafficDaily.objects.create(kind="vless", day=date.today(), uplink=100, downlink=200)
    out = io.StringIO()
    call_command("stats", "--days", "7", "--json", stdout=out)
    payload = json.loads(out.getvalue())
    assert payload["days"] == 7
    assert payload["traffic"] == {"uplink": 100, "downlink": 200, "total": 300}
    assert payload["by_inbound"][0]["kind"] == "vless"
    assert payload["top_users"][0]["user__name"] == "alice"


@pytest.mark.django_db
def test_stats_top_users_use_total_traffic():
    alice, _ = create_proxy_user("alice")
    bob, _ = create_proxy_user("bob")
    TrafficDaily.objects.create(user=alice, day=date.today(), uplink=100, downlink=0)
    TrafficDaily.objects.create(user=bob, day=date.today(), uplink=10, downlink=100)
    out = io.StringIO()
    call_command("stats", "--days", "1", "--json", stdout=out)
    payload = json.loads(out.getvalue())
    assert payload["top_users"][0]["user__name"] == "bob"


@pytest.mark.django_db
def test_stats_command_text():
    create_proxy_user("alice")
    out = io.StringIO()
    call_command("stats", "--days", "1", stdout=out)
    assert "Period: last 1 days" in out.getvalue()
    assert "Users:" in out.getvalue()


@pytest.mark.django_db
def test_stats_command_rejects_bad_days():
    with pytest.raises(CommandError):
        call_command("stats", "--days", "0", stdout=io.StringIO())


@pytest.mark.django_db
def test_user_traffic_export_console(admin_client):
    user, _ = create_proxy_user("alice")
    TrafficDaily.objects.create(user=user, day=date.today(), uplink=10, downlink=20)
    response = admin_client.get(f"/users/{user.pk}/traffic/?format=csv&days=30")
    assert response.status_code == 200
    assert "day,uplink,downlink,total" in response.content.decode()
    assert "10,20,30" in response.content.decode()
    assert AuditEvent.objects.filter(action="user.traffic_exported", target="alice").exists()


@pytest.mark.django_db
def test_user_traffic_export_cli(tmp_path):
    user, _ = create_proxy_user("alice")
    TrafficDaily.objects.create(user=user, day=date.today() - timedelta(days=1), uplink=5, downlink=6)
    output = tmp_path / "alice.json"
    call_command(
        "user",
        "traffic",
        "alice",
        "--days",
        "7",
        "--format",
        "json",
        "--output",
        str(output),
        stdout=io.StringIO(),
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload[0]["total"] == 11
    assert AuditEvent.objects.filter(action="user.traffic_exported", detail__source="cli").exists()


@pytest.mark.django_db
def test_user_traffic_export_bad_format(admin_client):
    user, _ = create_proxy_user("alice")
    assert admin_client.get(f"/users/{user.pk}/traffic/?format=yaml").status_code == 400
