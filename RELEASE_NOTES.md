# Ostium Server 0.2.17 — Release Notes

Ostium 0.2.17 makes automatic backups self-checking: every new archive is
verified immediately, and the latest automatic backup is re-verified
periodically. A backup that cannot be decrypted is now an alert, not a silent
failure.

## Added

- **Immediate verification** after every automatic backup.
- **Periodic verification** of the latest automatic backup when it has not been
  verified in 24 hours.
- **Alerts**
  - `backup_stale`: latest automatic backup is older than 30 hours;
  - `backup_missing`: the database record exists but the archive is gone;
  - `backup_verify_failed`: the latest automatic backup cannot be decrypted or
    fails manifest/SHA256 checks.
- **`ostium backup verify <path>`**: verifies a backup without restoring or
  changing state; writes `backup.verified` / `backup.verify_failed` audit.
- **System page**: the backup card shows the most recent automatic
  verification and warns on stale, missing or failed backups.
- **Doctor**: `Automatic backups` and `Backup verification` checks.

## Behaviour

- Verification reads the encrypted archive and checks the OSTB1 header,
  manifest, database SHA256, certificate count and runtime config.
- Failed verification keeps the file for diagnosis; it is not silently deleted.
- Periodic verification retries at most once per 24 hours after a failed
  attempt, avoiding audit/log flooding.
- Backup passwords remain outside the database, archives, audit details and
  logs.

## Verification

```text
488 passed, 3 skipped
coverage 90.11%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.17, revision 35/35
pre-upgrade backup created automatically
worker scheduled backup.verified for the latest automatic backup
ostium backup verify: PASS
doctor: Automatic backups / Backup verification PASS
alerts: none
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.17
docker pull ghcr.io/thzxxart/ostium-server:0.2.17
```

## Upgrade

0.2.0–0.2.16 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.17
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.17/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.17` and `:latest`
- GitHub Release: `v0.2.17`
