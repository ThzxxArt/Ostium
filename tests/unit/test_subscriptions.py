"""Endpoint and renderer tests."""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import yaml

from ostium.proxy.models import Inbound
from ostium.subscriptions.endpoints import build_endpoints
from ostium.subscriptions.renderers import (
    ProfileOptions,
    content_type_for,
    extension_for,
    render,
    render_base64,
    render_clash,
    render_singbox,
)
from ostium.subscriptions.services import normalize_target


@pytest.fixture
def all_inbounds(inbounds, certificate):
    hysteria = Inbound.objects.get(kind="hysteria2")
    hysteria.certificate = certificate
    hysteria.enabled = True
    hysteria.save()
    trojan = Inbound.objects.get(kind="trojan")
    trojan.certificate = certificate
    trojan.enabled = True
    # VLESS already owns TCP 443; a second TCP inbound must use another port.
    trojan.port = 8444
    trojan.save()
    return inbounds


@pytest.mark.django_db
def test_build_endpoints_order_and_fields(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    assert [item.protocol for item in endpoints] == ["vless", "hysteria2", "trojan", "shadowsocks"]
    assert all(item.server == "vpn.example.com" for item in endpoints)
    assert endpoints[0].reality_public_key
    assert endpoints[1].password == proxy_user.password
    assert endpoints[2].sni == "vpn.example.com"
    assert endpoints[3].ss_password == f"{all_inbounds[-1].params['server_key']}:{proxy_user.ss_password}"


@pytest.mark.django_db
def test_disabled_inbound_is_skipped(proxy_user, inbounds):
    for inbound in inbounds:
        inbound.enabled = False
        inbound.save(update_fields=["enabled"])
    assert build_endpoints(proxy_user, "vpn.example.com") == []


@pytest.mark.django_db
def test_uri_formats(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    vless = endpoints[0].to_uri()
    parsed = urlsplit(vless)
    assert parsed.scheme == "vless"
    query = parse_qs(parsed.query)
    assert query["security"] == ["reality"]
    assert query["pbk"] == [endpoints[0].reality_public_key]
    assert query["flow"] == ["xtls-rprx-vision"]
    assert unquote(parsed.fragment) == "vpn.example.com · Reality"

    hysteria = endpoints[1].to_uri()
    assert hysteria.startswith("hysteria2://")
    assert "pinSHA256=" in hysteria

    trojan = endpoints[2].to_uri()
    assert trojan.startswith("trojan://")
    assert "pcs=" in trojan

    ss = endpoints[3].to_uri()
    assert ss.startswith("ss://")
    assert endpoints[3].method.startswith("2022-")
    userinfo = unquote(ss.removeprefix("ss://").split("@", 1)[0])
    assert userinfo == f"{endpoints[3].method}:{endpoints[3].ss_password}"


@pytest.mark.django_db
def test_base64_round_trip(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    encoded = render_base64(endpoints)
    decoded = base64.b64decode(encoded).decode()
    assert decoded.count("\n") == 4
    assert decoded.startswith("vless://")


@pytest.mark.django_db
def test_clash_yaml(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    payload = yaml.safe_load(render_clash(endpoints))
    assert set(payload) == {"proxies", "proxy-groups", "rules"}
    assert len(payload["proxies"]) == 4
    assert payload["proxy-groups"][0]["name"] == "Ostium"
    stable = next(group for group in payload["proxy-groups"] if group["name"] == "Stable")
    assert stable["type"] == "fallback"
    assert stable["proxies"] and all("Hysteria2" not in name for name in stable["proxies"])
    assert payload["rules"][-1] == "MATCH,Ostium"
    assert "GEOIP,CN,DIRECT,no-resolve" not in payload["rules"]
    assert "DOMAIN-SUFFIX,cn,DIRECT" in payload["rules"]
    assert payload["proxies"][0]["reality-opts"]["public-key"]
    assert payload["proxies"][3]["udp"] is False
    # The profile must not override client DNS, ports, mode or GeoIP data.
    assert "dns" not in payload
    assert "mixed-port" not in payload
    assert "mode" not in payload
    assert "1.1.1.1" not in render_clash(endpoints)


@pytest.mark.django_db
def test_profile_options_are_opt_in(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    payload = yaml.safe_load(
        render_clash(
            endpoints,
            ProfileOptions(
                dns_mode="system",
                routing="global",
                include_client_settings=True,
                include_geodata=True,
            ),
        )
    )
    assert payload["mixed-port"] == 7890
    assert payload["dns"]["nameserver"] == ["223.5.5.5", "119.29.29.29"]
    assert "GEOIP,CN,DIRECT,no-resolve" in payload["rules"]
    assert "DOMAIN-SUFFIX,cn,DIRECT" not in payload["rules"]

    singbox = json.loads(
        render_singbox(
            endpoints,
            ProfileOptions(dns_mode="system"),
        )
    )
    assert singbox["dns"]["servers"][0]["server"] == "223.5.5.5"
    assert singbox["route"]["default_domain_resolver"] == "local"


@pytest.mark.django_db
def test_singbox_json(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    payload = json.loads(render_singbox(endpoints))
    assert payload["inbounds"][0]["listen_port"] == 7890
    assert payload["route"]["final"] == "Ostium"
    tags = [outbound["tag"] for outbound in payload["outbounds"]]
    assert "Auto" in tags and "Stable" in tags and "Ostium" in tags
    stable = next(outbound for outbound in payload["outbounds"] if outbound["tag"] == "Stable")
    assert stable["type"] == "selector"
    assert all("Hysteria2" not in tag for tag in stable["outbounds"])
    assert payload["outbounds"][0]["tls"]["reality"]["public_key"]
    assert payload["outbounds"][1]["tls"]["certificate_public_key_sha256"]
    assert payload["outbounds"][2]["tls"]["certificate_public_key_sha256"]
    assert "dns" not in payload
    assert "default_domain_resolver" not in payload["route"]
    assert "1.1.1.1" not in render_singbox(endpoints)


@pytest.mark.django_db
def test_profile_tuning_options(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    default_clash = yaml.safe_load(render_clash(endpoints))
    assert all("tfo" not in proxy and "smux" not in proxy for proxy in default_clash["proxies"])
    default_singbox = json.loads(render_singbox(endpoints))
    assert all(
        "tcp_fast_open" not in outbound and "multiplex" not in outbound for outbound in default_singbox["outbounds"][:4]
    )

    options = ProfileOptions(tcp_fast_open=True, multiplex=True)
    clash = yaml.safe_load(render_clash(endpoints, options))
    proxies = {proxy["type"]: proxy for proxy in clash["proxies"]}
    assert proxies["vless"]["tfo"] is True
    assert "smux" not in proxies["vless"]
    assert proxies["trojan"]["tfo"] is True
    assert proxies["trojan"]["smux"]["enabled"] is True
    assert proxies["trojan"]["smux"]["protocol"] == "h2mux"
    assert proxies["ss"]["tfo"] is True
    assert proxies["ss"]["smux"]["max-connections"] == 8
    assert "tfo" not in proxies["hysteria2"]
    assert "smux" not in proxies["hysteria2"]

    singbox = json.loads(render_singbox(endpoints, options))
    outbounds = singbox["outbounds"][:4]
    assert outbounds[0]["type"] == "vless"
    assert outbounds[0]["tcp_fast_open"] is True
    assert "multiplex" not in outbounds[0]
    assert outbounds[1]["type"] == "hysteria2"
    assert "tcp_fast_open" not in outbounds[1]
    assert "multiplex" not in outbounds[1]
    assert outbounds[2]["type"] == "trojan"
    assert outbounds[2]["tcp_fast_open"] is True
    assert outbounds[2]["multiplex"]["enabled"] is True
    assert outbounds[3]["type"] == "shadowsocks"
    assert outbounds[3]["multiplex"]["protocol"] == "h2mux"


@pytest.mark.django_db
def test_service_routing_rules(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    clash = yaml.safe_load(render_clash(endpoints))
    rules = clash["rules"]
    for domain in (
        "github.com",
        "githubusercontent.com",
        "google.com",
        "googlevideo.com",
        "hf.co",
        "youtube.com",
        "npmjs.org",
        "pypi.org",
        "docker.io",
    ):
        assert f"DOMAIN-SUFFIX,{domain},Services" in rules
    for mirror in ("registry.npmmirror.com", "hf-mirror.com", "docker.m.daocloud.io"):
        assert f"DOMAIN-SUFFIX,{mirror},DIRECT" in rules
    assert "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT" in rules
    assert rules.index("DOMAIN-SUFFIX,github.com,Services") < rules.index("DOMAIN-SUFFIX,cn,DIRECT")
    assert rules[-1] == "MATCH,Ostium"
    assert [group["name"] for group in clash["proxy-groups"][:2]] == ["Ostium", "Services"]

    singbox = json.loads(render_singbox(endpoints))
    routed: set[str] = set()
    direct: set[str] = set()
    quic_blocked = False
    for rule in singbox["route"]["rules"]:
        if rule.get("action") == "reject" and rule.get("network") == "udp" and 443 in rule.get("port", []):
            quic_blocked = True
            continue
        suffixes = rule.get("domain_suffix")
        if not isinstance(suffixes, list):
            continue
        if rule.get("outbound") == "Services":
            routed.update(suffixes)
        elif rule.get("outbound") == "direct":
            direct.update(suffixes)
    assert quic_blocked
    assert {
        "github.com",
        "google.com",
        "hf.co",
        "youtube.com",
        "npmjs.org",
        "pypi.org",
        "docker.io",
    } <= routed
    assert {"registry.npmmirror.com", "hf-mirror.com", "docker.m.daocloud.io"} <= direct
    assert any(outbound.get("tag") == "Services" for outbound in singbox["outbounds"])

    disabled = yaml.safe_load(render_clash(endpoints, ProfileOptions(service_rules=False)))
    assert "DOMAIN-SUFFIX,github.com,Services" not in disabled["rules"]
    assert "DOMAIN-SUFFIX,registry.npmmirror.com,DIRECT" not in disabled["rules"]
    disabled_singbox = json.loads(render_singbox(endpoints, ProfileOptions(service_rules=False)))
    assert not any(
        rule.get("outbound") == "Services" and rule.get("domain_suffix") for rule in disabled_singbox["route"]["rules"]
    )

    no_quic = yaml.safe_load(render_clash(endpoints, ProfileOptions(block_quic=False)))
    assert "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT" not in no_quic["rules"]
    no_quic_singbox = json.loads(render_singbox(endpoints, ProfileOptions(block_quic=False)))
    assert not any(
        rule.get("action") == "reject" and rule.get("network") == "udp" for rule in no_quic_singbox["route"]["rules"]
    )

    for domain in ("googleapis.cn", "gstatic.cn", "githubcopilot.com", "jsdelivr.net"):
        assert f"DOMAIN-SUFFIX,{domain},Services" in rules

    record = ProfileOptions(tls_fragment="record")
    record_clash = yaml.safe_load(render_clash(endpoints, record))
    proxies = {proxy["type"]: proxy for proxy in record_clash["proxies"]}
    assert proxies["vless"]["fragment"] is True
    assert proxies["trojan"]["fragment"] is True
    assert "fragment" not in proxies["hysteria2"]
    assert "fragment" not in proxies["ss"]
    record_singbox = json.loads(render_singbox(endpoints, record))
    assert record_singbox["outbounds"][0]["tls"]["record_fragment"] is True
    assert record_singbox["outbounds"][2]["tls"]["record_fragment"] is True
    assert "record_fragment" not in record_singbox["outbounds"][1]["tls"]
    assert "record_fragment" not in record_singbox["outbounds"][3]

    full_singbox = json.loads(render_singbox(endpoints, ProfileOptions(tls_fragment="full")))
    assert full_singbox["outbounds"][0]["tls"]["fragment"] is True
    assert "record_fragment" not in full_singbox["outbounds"][0]["tls"]
    default_singbox = json.loads(render_singbox(endpoints))
    assert "fragment" not in default_singbox["outbounds"][0]["tls"]
    assert "record_fragment" not in default_singbox["outbounds"][0]["tls"]

    global_rules = yaml.safe_load(render_clash(endpoints, ProfileOptions(routing="global")))["rules"]
    assert "DOMAIN-SUFFIX,github.com,Services" in global_rules
    assert "DOMAIN-SUFFIX,registry.npmmirror.com,DIRECT" not in global_rules
    assert "DOMAIN-SUFFIX,cn,DIRECT" not in global_rules


@pytest.mark.django_db
def test_render_dispatch(proxy_user, all_inbounds):
    endpoints = build_endpoints(proxy_user, "vpn.example.com")
    for target in ("base64", "uri", "clash", "singbox"):
        assert render(target, endpoints)
        assert content_type_for(target)
        assert extension_for(target)
    with pytest.raises(ValueError):
        render("unknown", endpoints)


def test_normalize_target():
    assert normalize_target(None) == "base64"
    assert normalize_target("base64") == "base64"
    assert normalize_target("sing-box") == "singbox"
    assert normalize_target("clash-meta") == "clash"
    assert normalize_target("nope") is None
