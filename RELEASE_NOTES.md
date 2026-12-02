# Ostium Server 0.2.26 — Release Notes

Ostium 0.2.26 adds user-import updates, API import, and opt-in subscription
revalidation with ETag.

## Added

- **User import update mode**
  - CLI `--update`;
  - console "更新已存在用户" checkbox;
  - API `"update": true`;
  - updates quota/cycle/expiry/note/enabled without rotating credentials.
- **`POST /api/v1/users/import`**
  - JSON list or `{users, dry_run, update}`;
  - returns created/updated/skipped/errors.
- **Subscription revalidation mode**
  - setting `subscription_cache_mode=revalidate`;
  - `Cache-Control: private, no-cache`;
  - `ETag` + `If-None-Match` 304;
  - default remains strict `private, no-store`.

## Fixed

- Partial user imports only update fields present in the input, preserving
  omitted attributes.

## Verification

```text
584 passed, 3 skipped
coverage 90.06%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.26, revision 44/44
CLI import --update --dry-run: updated 1
API import dry-run: updated 1
subscription default header: private, no-store
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.26
docker pull ghcr.io/thzxxart/ostium-server:0.2.26
```

## Upgrade

0.2.0–0.2.25 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.26
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.26/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.26` and `:latest`
- GitHub Release: `v0.2.26`
