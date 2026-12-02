# Ostium Server 0.2.23 — Release Notes

Ostium 0.2.23 closes the traffic-statistics loop: protocol share on the dashboard,
CLI summaries, per-user daily export and retention for inbound history.

## Added

- **Dashboard protocol share**: today's traffic for all four inbounds with
  percentages.
- **`ostium stats --days 7 [--json]`**: traffic totals, per-inbound breakdown,
  user counts and top users.
- **Per-user traffic export**:
  - user detail page CSV download;
  - `ostium user traffic alice --days 30 --format csv|json`;
  - audit event `user.traffic_exported`.
- **Traffic retention**: `InboundTrafficDaily` is pruned with the existing
  `traffic_retention_days` window.

## Verification

```text
558 passed, 3 skipped
coverage 90.15%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.23, revision 41/41
pre-upgrade backup created automatically
ostium stats --days 1: all four inbounds and top user shown
user traffic export: 5 CSV rows
today inbound rows: vless / trojan / hysteria2 / shadowsocks
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.23
docker pull ghcr.io/thzxxart/ostium-server:0.2.23
```

## Upgrade

0.2.0–0.2.22 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.23
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.23/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.23` and `:latest`
- GitHub Release: `v0.2.23`
