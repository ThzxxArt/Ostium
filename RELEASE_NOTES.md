# Ostium Server 0.2.20 — Release Notes

Ostium 0.2.20 focuses on management efficiency: API keys in the console, portable
user inventories and safe bulk user operations.

## Added

1. **Console API keys**
   - create `read` / `write` scoped keys;
   - the plaintext is shown once, never stored in audit/logs;
   - revoke with one click;
   - see prefix, expiry, last use and owner.
2. **User export**
   - console CSV/JSON download;
   - `ostium user export --format csv|json --output ...`;
   - excludes UUIDs, passwords and subscription tokens.
3. **User import**
   - `ostium user import users.csv|users.json`;
   - `--dry-run` validates without writing;
   - existing names are skipped; imported users receive fresh credentials.
4. **Bulk user operations**
   - `ostium user bulk --status ... --enable|--disable|--reset-usage|--delete`;
   - `--dry-run` previews the matched users;
   - deletion requires `--yes`.

## Verification

```text
533 passed, 3 skipped
coverage 90.24%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.20
docker pull ghcr.io/thzxxart/ostium-server:0.2.20
```

## Upgrade

0.2.0–0.2.19 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.20
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.20/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.20` and `:latest`
- GitHub Release: `v0.2.20`
