# Ostium Server 0.2.24 — Release Notes

Ostium 0.2.24 closes the gap between console actions and automation APIs: user
import in the console, backup copy, and user export/traffic endpoints.

## Added

- **Console user import**
  - upload CSV/JSON;
  - dry-run preview before writing;
  - row-level errors and created/skipped counts;
  - same validation as `ostium user import`.
- **Backup copy action** on the backup detail page.
- **API**
  - `GET /api/v1/users/export?fmt=csv|json&status=&q=`;
  - `GET /api/v1/users/{id}/traffic?days=30`;
  - `POST /api/v1/backups/{id}/copy`.

## Fixed

- User import rules are now shared between CLI and console, avoiding drift in
  name/quota/cycle/expiry validation.

## Verification

```text
566 passed, 3 skipped
coverage 90.06%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.24, revision 42/42
API user export: 1 user, no credentials
API user traffic: 5 rows
API backup copy: returns 400 when the copy command is not configured
temporary API keys: revoked
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.24
docker pull ghcr.io/thzxxart/ostium-server:0.2.24
```

## Upgrade

0.2.0–0.2.23 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.24
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.24/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.24` and `:latest`
- GitHub Release: `v0.2.24`
