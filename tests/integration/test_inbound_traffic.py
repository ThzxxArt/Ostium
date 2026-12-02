"""Per-inbound traffic accounting and surfaces."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from ostium.proxy.models import InboundTrafficDaily


@pytest.mark.django_db
def test_inbounds_page_shows_today_and_month_traffic(admin_client, inbounds):
    today = timezone.localdate()
    InboundTrafficDaily.objects.create(kind="vless", day=today, uplink=100, downlink=200)
    InboundTrafficDaily.objects.create(kind="vless", day=today - timedelta(days=10), uplink=1000, downlink=2000)
    InboundTrafficDaily.objects.create(kind="trojan", day=today, uplink=7, downlink=9)
    response = admin_client.get("/inbounds/")
    assert response.status_code == 200
    records = {record.kind: record for record in response.context["records"]}
    assert records["vless"].traffic_today["total"] == 300
    assert records["vless"].traffic_month["total"] == 3300
    assert records["trojan"].traffic_today["total"] == 16
    assert records["hysteria2"].traffic_today["total"] == 0


@pytest.mark.django_db
def test_dashboard_shows_inbound_share(admin_client, inbounds):
    today = timezone.localdate()
    InboundTrafficDaily.objects.create(kind="vless", day=today, uplink=75, downlink=75)
    InboundTrafficDaily.objects.create(kind="trojan", day=today, uplink=25, downlink=25)
    response = admin_client.get("/")
    assert response.status_code == 200
    share = {item["kind"]: item for item in response.context["inbound_share"]}
    assert share["vless"]["total"] == 150
    assert share["vless"]["percent"] == 75.0
    assert share["trojan"]["percent"] == 25.0
    assert share["hysteria2"]["percent"] == 0


@pytest.mark.django_db
def test_stats_inbound_api(api_client, inbounds):
    today = timezone.localdate()
    InboundTrafficDaily.objects.create(kind="vless", day=today, uplink=100, downlink=200)
    response = api_client.get("/api/v1/stats/inbounds?days=30")
    assert response.status_code == 200
    payload = response.json()
    assert payload["days"] == 30
    assert payload["series"][0]["kind"] == "vless"
    assert payload["series"][0]["uplink"] == 100


@pytest.mark.django_db
def test_stats_overview_includes_inbound_today(api_client, inbounds):
    today = timezone.localdate()
    InboundTrafficDaily.objects.create(kind="trojan", day=today, uplink=4, downlink=6)
    response = api_client.get("/api/v1/stats/overview")
    assert response.status_code == 200
    payload = response.json()
    assert payload["today_by_inbound"] == [{"kind": "trojan", "uplink": 4, "downlink": 6}]


@pytest.mark.django_db
def test_metrics_include_inbound_traffic(admin_client, inbounds):
    today = timezone.localdate()
    InboundTrafficDaily.objects.create(kind="shadowsocks", day=today, uplink=12, downlink=34)
    response = admin_client.get("/metrics")
    body = response.content.decode()
    assert "ostium_inbound_traffic_bytes{" in body
    assert 'kind="shadowsocks"' in body
    assert 'direction="uplink"' in body
    assert 'direction="downlink"' in body
    assert " 12.0" in body
    assert " 34.0" in body
