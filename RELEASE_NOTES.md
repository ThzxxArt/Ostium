# Ostium Server 0.2.29 — Release Notes

Ostium 0.2.29 adds multi-select user management across the console, API and
CLI, and closes the loop on quota alert lifecycle.

## Added

- **Console bulk user actions**
  - select users on the Users page;
  - enable, disable, reset usage, rotate subscription token, rotate credentials
    or delete in one action;
  - per-user audit events plus a `user.bulk` summary.
- **API bulk endpoint**
  - `POST /api/v1/users/bulk` with `action`, `ids` and optional `dry_run`;
  - returns `count` and `missing` user IDs.
- **CLI bulk rotations**
  - `ostium user bulk --rotate-subscription`;
  - `ostium user bulk --rotate-credentials`.
- **`quota_exceeded` alert** when a user is automatically disabled for
  exceeding the quota.

## Fixed

- Quota threshold and over-limit alerts are resolved when a user is disabled,
  reset, enabled under quota, switched to unlimited quota or deleted.
- Subscription `If-None-Match` supports weak validators (`W/`), comma-separated
  ETag lists and `*` in revalidate mode.

## Verification

```text
612 passed, 3 skipped
coverage 90.26%
UI 9 passed
ruff / format / mypy / djlint / shellcheck passed
mkdocs --strict passed
package verify passed
pip-audit passed
CI / UI / clients+compose E2E
```

## Server verification

The production instance was upgraded in place and verified without mutating
production users:

```text
healthz / readyz: 200, version 0.2.29, revision 48/48
doctor: 24 PASS, 1 WARN, 0 FAIL
CLI bulk --disable --dry-run: Would disable 1 user(s)
API bulk dry-run: count=1, missing=[], dry_run=true
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.29
docker pull ghcr.io/thzxxart/ostium-server:0.2.29
```

## Upgrade

0.2.0–0.2.28 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.29
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.29/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.29` and `:latest`
- GitHub Release: `v0.2.29`
