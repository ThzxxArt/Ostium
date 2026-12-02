# Ostium Server 0.2.21 — Release Notes

Ostium 0.2.21 adds per-line traffic visibility: daily accounting for each inbound,
shown in the console, API and Prometheus.

## Added

- **Per-inbound traffic accounting**
  - samples `inbound>>>{tag}>>>traffic` from the sing-box stats API every 60s;
  - stores daily uplink/downlink per protocol in `InboundTrafficDaily`;
  - flushes pending counters on worker shutdown.
- **Inbounds page**: today and 30-day traffic for VLESS, Hysteria2, Trojan and
  Shadowsocks 2022.
- **API**: `GET /api/v1/stats/inbounds?days=30`; `today_by_inbound` in
  `GET /api/v1/stats/overview`.
- **Prometheus**: `ostium_inbound_traffic_bytes{kind,direction}`.
- **Migration**: `proxy.0003_inboundtrafficdaily`.

## Verification

```text
540 passed, 3 skipped
coverage 90.19%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.21, revision 39/39
migration proxy.0003_inboundtrafficdaily: OK
pre-upgrade backup created automatically
local VLESS smoke request: HTTP 204
today traffic rows: vless / trojan / hysteria2 / shadowsocks
GET /api/v1/stats/inbounds: 4 rows
Prometheus: 8 inbound traffic series
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.21
docker pull ghcr.io/thzxxart/ostium-server:0.2.21
```

## Upgrade

0.2.0–0.2.20 can upgrade in place; the upgrade runs the new proxy migration:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.21
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.21/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.21` and `:latest`
- GitHub Release: `v0.2.21`
