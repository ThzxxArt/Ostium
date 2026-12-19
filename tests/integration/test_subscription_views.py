"""Subscription HTTP endpoint tests."""

from __future__ import annotations

import base64
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from ostium.proxy.models import ProxyUser


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def url(user: ProxyUser, suffix: str = "") -> str:
    return f"/sub/{user.reveal_subscription_token()}{suffix}"


@pytest.mark.django_db
def test_default_base64(client, proxy_user, vless_inbound):
    response = client.get(url(proxy_user))
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/plain")
    assert response["Cache-Control"] == "private, no-store"
    assert response["X-Robots-Tag"] == "noindex, nofollow"
    assert "Subscription-Userinfo" in response
    assert "Profile-Update-Interval" in response
    decoded = base64.b64decode(response.content).decode()
    assert decoded.startswith("vless://")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("suffix", "content_type"),
    [
        ("?target=uri", "text/plain"),
        ("?target=clash", "text/yaml"),
        ("?target=singbox", "application/json"),
        ("/clash", "text/yaml"),
        ("/singbox", "application/json"),
        ("/v2ray", "text/plain"),
    ],
)
def test_targets(client, proxy_user, vless_inbound, suffix, content_type):
    response = client.get(url(proxy_user, suffix))
    assert response.status_code == 200
    assert response["Content-Type"].startswith(content_type)


@pytest.mark.django_db
def test_profiles_do_not_override_client_dns(client, proxy_user, vless_inbound):
    import json

    import yaml

    clash = yaml.safe_load(client.get(url(proxy_user, "/clash")).content)
    assert "dns" not in clash
    assert "mixed-port" not in clash
    assert all(not rule.startswith("GEOIP,") for rule in clash["rules"])
    singbox = json.loads(client.get(url(proxy_user, "/singbox")).content)
    assert "dns" not in singbox
    assert "default_domain_resolver" not in singbox["route"]


@pytest.mark.django_db
def test_profile_tuning_query_parameters(client, proxy_user, inbounds):
    import json

    import yaml

    default = json.loads(client.get(url(proxy_user, "?target=singbox")).content)
    assert "tcp_fast_open" not in default["outbounds"][0]

    response = client.get(url(proxy_user, "/singbox?tfo=1&mux=1"))
    payload = json.loads(response.content)
    assert payload["outbounds"][0]["type"] == "vless"
    assert payload["outbounds"][0]["tcp_fast_open"] is True
    assert "multiplex" not in payload["outbounds"][0]
    assert payload["outbounds"][1]["type"] == "shadowsocks"
    assert payload["outbounds"][1]["tcp_fast_open"] is True
    assert payload["outbounds"][1]["multiplex"]["enabled"] is True
    clash = yaml.safe_load(client.get(url(proxy_user, "/clash?tcp_fast_open=1&multiplex=1")).content)
    assert any(proxy.get("tfo") for proxy in clash["proxies"])
    assert any(proxy.get("smux", {}).get("enabled") for proxy in clash["proxies"])
    assert "tcp_fast_open" not in json.loads(client.get(url(proxy_user, "/singbox?tfo=0")).content)["outbounds"][0]


@pytest.mark.django_db
def test_service_rules_query_toggle(client, proxy_user, vless_inbound):
    import json

    default_clash = client.get(url(proxy_user, "/clash")).content.decode()
    assert "DOMAIN-SUFFIX,github.com,Services" in default_clash
    assert "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT" in default_clash
    disabled_clash = client.get(url(proxy_user, "/clash?services=0")).content.decode()
    assert "DOMAIN-SUFFIX,github.com,Services" not in disabled_clash
    assert "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT" in disabled_clash
    no_quic = client.get(url(proxy_user, "/clash?quic=0")).content.decode()
    assert "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT" not in no_quic
    disabled_singbox = json.loads(client.get(url(proxy_user, "/singbox?service_rules=0&quic=0")).content)
    assert not any(
        rule.get("outbound") == "Services" and rule.get("domain_suffix") for rule in disabled_singbox["route"]["rules"]
    )
    assert not any(
        rule.get("action") == "reject" and rule.get("network") == "udp" for rule in disabled_singbox["route"]["rules"]
    )


@pytest.mark.django_db
def test_tls_fragment_query_parameters(client, proxy_user, inbounds):
    import json

    default = json.loads(client.get(url(proxy_user, "/singbox")).content)
    assert "record_fragment" not in default["outbounds"][0]["tls"]
    assert "fragment" not in default["outbounds"][0]["tls"]
    record = json.loads(client.get(url(proxy_user, "/singbox?fragment=record")).content)
    assert record["outbounds"][0]["tls"]["record_fragment"] is True
    full = json.loads(client.get(url(proxy_user, "/singbox?tls_fragment=full")).content)
    assert full["outbounds"][0]["tls"]["fragment"] is True
    clash = client.get(url(proxy_user, "/clash?fragment=1")).content.decode()
    assert "fragment: true" in clash
    off = json.loads(client.get(url(proxy_user, "/singbox?fragment=off")).content)
    assert "record_fragment" not in off["outbounds"][0]["tls"]


@pytest.mark.django_db
def test_revalidate_mode_supports_etag_304(client, proxy_user, vless_inbound):
    from constance import config

    config.subscription_cache_mode = "revalidate"
    response = client.get(url(proxy_user))
    assert response["Cache-Control"] == "private, no-cache"
    etag = response["ETag"]
    assert etag.startswith('"') and etag.endswith('"')

    response = client.get(url(proxy_user), HTTP_IF_NONE_MATCH=etag)
    assert response.status_code == 304
    assert response.content == b""
    assert response["ETag"] == etag


@pytest.mark.django_db
def test_revalidate_mode_accepts_weak_list_and_star_etags(client, proxy_user, vless_inbound):
    from constance import config

    config.subscription_cache_mode = "revalidate"
    etag = client.get(url(proxy_user))["ETag"]
    assert client.get(url(proxy_user), HTTP_IF_NONE_MATCH=f"W/{etag}").status_code == 304
    assert client.get(url(proxy_user), HTTP_IF_NONE_MATCH=f'"other", {etag}').status_code == 304
    assert client.get(url(proxy_user), HTTP_IF_NONE_MATCH="*").status_code == 304
    assert client.get(url(proxy_user), HTTP_IF_NONE_MATCH='"different"').status_code == 200


@pytest.mark.django_db
def test_default_cache_mode_has_no_etag(client, proxy_user, vless_inbound):
    assert "ETag" not in client.get(url(proxy_user))


@pytest.mark.django_db
def test_unknown_target(client, proxy_user, vless_inbound):
    assert client.get(url(proxy_user, "?target=nope")).status_code == 400


@pytest.mark.django_db
def test_unknown_token(client):
    assert client.get("/sub/" + "a" * 43).status_code == 404
    assert client.get("/sub/short").status_code == 404


@pytest.mark.django_db
def test_disabled_user(client, proxy_user, vless_inbound):
    proxy_user.enabled = False
    proxy_user.save(update_fields=["enabled"])
    assert client.get(url(proxy_user)).status_code == 403


@pytest.mark.django_db
def test_expired_user(client, proxy_user, vless_inbound):
    proxy_user.expires_at = timezone.now() - timedelta(seconds=1)
    proxy_user.save(update_fields=["expires_at"])
    assert client.get(url(proxy_user)).status_code == 403


@pytest.mark.django_db
def test_quota_exceeded(client, proxy_user, vless_inbound):
    proxy_user.used_bytes = proxy_user.quota_bytes
    proxy_user.save(update_fields=["used_bytes"])
    assert client.get(url(proxy_user)).status_code == 403


@pytest.mark.django_db
def test_no_enabled_inbounds(client, proxy_user, inbounds):
    for inbound in inbounds:
        inbound.enabled = False
        inbound.save(update_fields=["enabled"])
    assert client.get(url(proxy_user)).status_code == 403


@pytest.mark.django_db
def test_head_request(client, proxy_user, vless_inbound):
    response = client.head(url(proxy_user))
    assert response.status_code == 200
    assert response.content == b""
