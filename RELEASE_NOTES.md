# Ostium Server 0.2.22 — Release Notes

Ostium 0.2.22 focuses on certificate renewal visibility and two correctness fixes
from recent releases.

## Added

- **`ostium cert status`**: certbot timer state, Caddy entrypoint certificate
  days and line-certificate inventory.
- **Certificates page renewal panel**: same status in the console.
- **Doctor `Certbot timer` check**: warns when `certbot.timer` is inactive.
- **Worker alert** `entrypoint_certificate_expiring` when the Caddy certificate
  has 14 days or fewer remaining.
- **User export filters**: console export respects `status`/`q`; CLI export adds
  `--status` and `--query`.

## Fixed

- `ostium_backup_copy_ok` now reports 1 only when an offsite copy command is
  configured and its last execution succeeded.
- Bulk-user status filtering now shares the same logic as the console, keeping
  expired/disabled semantics consistent.

## Verification

```text
551 passed, 3 skipped
coverage 90.20%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.22, revision 40/40
certbot.timer: active
Caddy certificate: 76 days remaining
line certificates: 1 total, 0 expiring, 0 expired
doctor: Certbot timer PASS
metrics: backup copy configured 0, copy ok 0
user export --status active: 1 user
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.22
docker pull ghcr.io/thzxxart/ostium-server:0.2.22
```

## Upgrade

0.2.0–0.2.21 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.22
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.22/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.22` and `:latest`
- GitHub Release: `v0.2.22`
