# Ostium Server 0.2.27 — Release Notes

Ostium 0.2.27 adds email alerting and strengthens backup verification against
malformed database fixtures.

## Added

- **Email alerts**
  - uses the existing `OSTIUM_EMAIL_URL` / `OSTIUM_EMAIL_FROM` settings;
  - `email_enabled` and comma-separated `alert_email_to`;
  - test email button on Settings;
  - audit `email.sent` / `email.failed` / `email.tested`.
- **Backup fixture validation**
  - `database.json` must be a JSON list and a loadable Django fixture;
  - applies to console verify, API verify and `restore --dry-run`.

## Fixed

- Backups with a valid SHA256 but malformed fixture data no longer pass
  verification.

## Verification

```text
593 passed, 3 skipped
coverage 90.05%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.27, revision 45/45
backup verify with fixture parsing: PASS
preflight: 23 PASS, 1 WARN, 0 FAIL
email alerts: not enabled in production
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.27
docker pull ghcr.io/thzxxart/ostium-server:0.2.27
```

## Upgrade

0.2.0–0.2.26 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.27
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.27/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.27` and `:latest`
- GitHub Release: `v0.2.27`
