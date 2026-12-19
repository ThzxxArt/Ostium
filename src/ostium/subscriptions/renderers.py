"""Subscription renderers for Base64 URI, Clash/Mihomo, sing-box and plain URI."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

import yaml

from .endpoints import Endpoint
from .service_catalog import DIRECT_MIRROR_DOMAINS, SERVICE_GROUPS


@dataclass(frozen=True, slots=True)
class ProfileOptions:
    """Policy for generated client profiles.

    The defaults are intentionally client-owned: no DNS override, no client
    ports/global settings, no external GeoIP database. Alternative values are
    useful for tests and for future opt-in profiles, without changing the
    default subscription behavior.
    """

    dns_mode: str = "client"  # client | system
    routing: str = "cn-direct"  # cn-direct | global
    include_client_settings: bool = False
    include_geodata: bool = False
    tcp_fast_open: bool = False
    multiplex: bool = False
    service_rules: bool = True
    block_quic: bool = True
    tls_fragment: str = "off"  # off | record | full


DEFAULT_PROFILE = ProfileOptions()

_TCP_PROTOCOLS = frozenset({"vless", "trojan", "shadowsocks"})
_TLS_PROTOCOLS = frozenset({"vless", "trojan"})
# XTLS Vision has its own multiplexing and Hysteria2 is UDP, so smux-style
# multiplexing is only offered for Trojan and Shadowsocks 2022.
_MUX_PROTOCOLS = frozenset({"trojan", "shadowsocks"})
_MUX_STREAMS = 8


def _apply_clash_tuning(proxy: dict, protocol: str, options: ProfileOptions) -> dict:
    if options.tcp_fast_open and protocol in _TCP_PROTOCOLS:
        proxy["tfo"] = True
    if options.multiplex and protocol in _MUX_PROTOCOLS:
        proxy["smux"] = {
            "enabled": True,
            "protocol": "h2mux",
            "max-connections": _MUX_STREAMS,
            "padding": True,
        }
    if options.tls_fragment != "off" and protocol in _TLS_PROTOCOLS:
        proxy["fragment"] = True
    return proxy


def _apply_singbox_tuning(outbound: dict, protocol: str, options: ProfileOptions) -> dict:
    if options.tcp_fast_open and protocol in _TCP_PROTOCOLS:
        outbound["tcp_fast_open"] = True
    if options.multiplex and protocol in _MUX_PROTOCOLS:
        outbound["multiplex"] = {
            "enabled": True,
            "protocol": "h2mux",
            "max_streams": _MUX_STREAMS,
            "padding": True,
        }
    if options.tls_fragment in {"record", "full"} and protocol in _TLS_PROTOCOLS:
        tls = outbound.get("tls")
        if isinstance(tls, dict):
            if options.tls_fragment == "record":
                tls["record_fragment"] = True
            else:
                tls["fragment"] = True
    return outbound


def render_uri_list(endpoints: list[Endpoint]) -> str:
    return "\n".join(endpoint.to_uri() for endpoint in endpoints) + "\n"


def render_base64(endpoints: list[Endpoint]) -> str:
    return base64.b64encode(render_uri_list(endpoints).encode("utf-8")).decode("ascii")


def _proxy_names(endpoints: list[Endpoint]) -> list[str]:
    return [endpoint.name for endpoint in endpoints]


def _clash_dns() -> dict:
    """Reachable bootstrap DNS, only used when explicitly opted in."""

    return {
        "enable": True,
        "ipv6": False,
        "enhanced-mode": "fake-ip",
        "fake-ip-range": "198.18.0.1/16",
        "default-nameserver": ["223.5.5.5", "119.29.29.29"],
        "nameserver": ["223.5.5.5", "119.29.29.29"],
        "proxy-server-nameserver": ["223.5.5.5", "119.29.29.29"],
    }


def render_clash(endpoints: list[Endpoint], options: ProfileOptions | None = None) -> str:
    options = options or DEFAULT_PROFILE
    names = _proxy_names(endpoints)
    stable_names = [endpoint.name for endpoint in endpoints if endpoint.protocol != "hysteria2"]
    # A subscription should only describe proxies, groups and routing rules.
    # Ports, LAN access, mode, logging, IPv6 and DNS belong to the client;
    # shipping them overrides the user's settings and can make imports fail on
    # clients whose defaults or ports differ.
    # Avoid GEOIP/GEOSITE rules by default: they require an external
    # MMDB/geosite database. If the client has no database, mihomo refuses
    # to load the profile. DOMAIN-SUFFIX,cn needs no external data.
    rules = [
        "DOMAIN,localhost,DIRECT",
        "DOMAIN-SUFFIX,local,DIRECT",
        "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
        "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
        "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
        "IP-CIDR,169.254.0.0/16,DIRECT,no-resolve",
        "IP-CIDR6,::1/128,DIRECT,no-resolve",
    ]
    if options.block_quic:
        rules.append("AND,((NETWORK,UDP),(DST-PORT,443)),REJECT")
    if options.service_rules:
        if options.routing == "cn-direct":
            rules.extend(f"DOMAIN-SUFFIX,{domain},DIRECT" for domain in DIRECT_MIRROR_DOMAINS)
        for group in SERVICE_GROUPS:
            rules.extend(f"DOMAIN-SUFFIX,{domain},Services" for domain in group.domains)
    if options.routing == "cn-direct":
        rules.append("DOMAIN-SUFFIX,cn,DIRECT")
    if options.include_geodata:
        rules.append("GEOIP,CN,DIRECT,no-resolve")
    rules.append("MATCH,Ostium")
    config = {
        "proxies": [
            _apply_clash_tuning(endpoint.to_clash_proxy(), endpoint.protocol, options) for endpoint in endpoints
        ],
        "proxy-groups": [
            {
                "name": "Ostium",
                "type": "select",
                "proxies": ["Auto", *(["Stable"] if stable_names else []), *names],
            },
            {
                "name": "Services",
                "type": "select",
                "proxies": ["Auto", *(["Stable"] if stable_names else []), *names],
            },
            {
                "name": "Auto",
                "type": "url-test",
                "url": "https://www.gstatic.com/generate_204",
                "interval": 180,
                "tolerance": 50,
                "proxies": names,
            },
            *(
                [
                    {
                        "name": "Stable",
                        "type": "fallback",
                        "url": "https://www.gstatic.com/generate_204",
                        "interval": 180,
                        "proxies": stable_names,
                    }
                ]
                if stable_names
                else []
            ),
        ],
        "rules": rules,
    }
    if options.dns_mode == "system":
        config["dns"] = _clash_dns()
    if options.include_client_settings:
        config = {
            "mixed-port": 7890,
            "allow-lan": False,
            "bind-address": "127.0.0.1",
            "mode": "rule",
            "log-level": "info",
            "ipv6": False,
            **config,
        }
    return yaml.safe_dump(config, sort_keys=False, allow_unicode=True, default_flow_style=False)


def render_singbox(endpoints: list[Endpoint], options: ProfileOptions | None = None) -> str:
    options = options or DEFAULT_PROFILE
    names = _proxy_names(endpoints)
    stable_names = [endpoint.name for endpoint in endpoints if endpoint.protocol != "hysteria2"]
    outbounds: list[dict] = [
        _apply_singbox_tuning(endpoint.to_singbox_outbound(), endpoint.protocol, options) for endpoint in endpoints
    ]
    outbounds.append(
        {
            "type": "urltest",
            "tag": "Auto",
            "outbounds": names,
            "url": "https://www.gstatic.com/generate_204",
            "interval": "3m",
            "tolerance": 50,
        }
    )
    if stable_names:
        outbounds.append(
            {
                "type": "selector",
                "tag": "Stable",
                "outbounds": stable_names,
                "default": stable_names[0],
            }
        )
    outbounds.append(
        {
            "type": "selector",
            "tag": "Ostium",
            "outbounds": ["Auto", *(["Stable"] if stable_names else []), *names, "direct"],
            "default": "Auto",
        }
    )
    outbounds.append(
        {
            "type": "selector",
            "tag": "Services",
            "outbounds": ["Auto", *(["Stable"] if stable_names else []), *names],
            "default": "Auto",
        }
    )
    outbounds.append({"type": "direct", "tag": "direct"})
    route_rules: list[dict] = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"ip_is_private": True, "outbound": "direct"},
    ]
    if options.block_quic:
        route_rules.append({"network": "udp", "port": [443], "action": "reject"})
    if options.service_rules:
        if options.routing == "cn-direct":
            route_rules.append({"domain_suffix": list(DIRECT_MIRROR_DOMAINS), "outbound": "direct"})
        for group in SERVICE_GROUPS:
            route_rules.append({"domain_suffix": list(group.domains), "outbound": "Services"})
    if options.routing == "cn-direct":
        route_rules.append({"domain_suffix": ["cn"], "outbound": "direct"})
    config = {
        "log": {"level": "info", "timestamp": True},
        # Keep DNS out of the generated profile by default; sing-box falls
        # back to the system resolver, which is what the client already uses.
        "inbounds": [
            {
                "type": "mixed",
                "tag": "mixed-in",
                "listen": "127.0.0.1",
                "listen_port": 7890,
            }
        ],
        "outbounds": outbounds,
        "route": {
            "rules": route_rules,
            "final": "Ostium",
            "auto_detect_interface": True,
        },
        "experimental": {"cache_file": {"enabled": True}},
    }
    if options.dns_mode == "system":
        config["dns"] = {
            "servers": [{"type": "udp", "tag": "local", "server": "223.5.5.5"}],
            "final": "local",
            "strategy": "ipv4_only",
        }
        config["route"]["default_domain_resolver"] = "local"
    return json.dumps(config, indent=2, ensure_ascii=False) + "\n"


def content_type_for(target: str) -> str:
    return {
        "base64": "text/plain; charset=utf-8",
        "uri": "text/plain; charset=utf-8",
        "clash": "text/yaml; charset=utf-8",
        "singbox": "application/json; charset=utf-8",
    }[target]


def extension_for(target: str) -> str:
    return {"base64": "txt", "uri": "txt", "clash": "yaml", "singbox": "json"}[target]


def render(target: str, endpoints: list[Endpoint], options: ProfileOptions | None = None) -> str:
    if target == "base64":
        return render_base64(endpoints)
    if target == "uri":
        return render_uri_list(endpoints)
    if target == "clash":
        return render_clash(endpoints, options)
    if target == "singbox":
        return render_singbox(endpoints, options)
    raise ValueError(f"Unknown subscription target: {target}")
