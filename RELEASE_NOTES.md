# Ostium Server 0.2.25 — Release Notes

Ostium 0.2.25 adds webhook testability, manual certificate renewal and two
visibility fixes.

## Added

- **Test Webhook** button on Settings → Notifications; writes `webhook.tested`.
- **`ostium cert renew [--dry-run]`**
  - root-only certbot wrapper;
  - post-renew `cert sync`;
  - audit `certificate.renewed`.
- **API-key last used IP** in the console table.
- **Webhook delivery audit** `webhook.sent` / `webhook.failed`.

## Fixed

- `ostium stats` top users are ranked by total traffic instead of uplink only.

## Verification

```text
577 passed, 3 skipped
coverage 90.05%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.25, revision 43/43
pre-upgrade backup created automatically
ostium stats: four inbound rows and top user
ostium cert status: certbot.timer active, Caddy certificate 76 days
webhook: not configured in production
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.25
docker pull ghcr.io/thzxxart/ostium-server:0.2.25
```

## Upgrade

0.2.0–0.2.24 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.25
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.25/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.25` and `:latest`
- GitHub Release: `v0.2.25`
