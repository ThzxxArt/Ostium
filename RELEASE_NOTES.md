# Ostium Server 0.2.18 — Release Notes

Ostium 0.2.18 adds the missing disaster-recovery step: an optional, audited
offsite copy hook for automatic backups. The command is configured in the
environment, never in the database or a backup archive.

## Added

- **Offsite copy hook**
  - `OSTIUM_BACKUP_COPY_COMMAND` in `/etc/ostium/ostium.env` or the Docker env
    file;
  - `{file}` is replaced with the new automatic backup path;
  - runs without a shell, with a 300-second timeout;
  - runs only after the automatic backup is created and verified.
- **`ostium backup copy <path>`** for manual copies of any backup.
- **Audit**: `backup.copied`, `backup.copy_failed`.
- **Alert**: `backup_copy_failed` when a configured copy fails; local backup is
  kept and remains usable.
- **System page**: offsite-copy state and latest result.
- **Doctor**: `Offsite copy` check warns when unconfigured or when the last copy
  failed.
- **Env examples** and rclone/object-storage guidance.

## Behaviour

- The command is split with `shlex` and executed without a shell. Passwords and
  tokens must live in rclone/S3 configuration, not in the command.
- stdout/stderr are not written to audit details; only exit status and duration
  are recorded.
- Same-disk backups remain a local recovery point, not disaster recovery. The UI
  and doctor explicitly say so when offsite copy is not configured.

## Verification

```text
503 passed, 3 skipped
coverage 90.17%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.18, revision 36/36
pre-upgrade backup created automatically
backup copy smoke test: PASS
source and copied archive SHA256: identical
audit: backup.copied
doctor: Automatic backups / Backup verification PASS
doctor: Offsite copy WARN (copy command not configured in production)
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.18
docker pull ghcr.io/thzxxart/ostium-server:0.2.18
```

## Upgrade

0.2.0–0.2.17 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.18
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.18/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.18` and `:latest`
- GitHub Release: `v0.2.18`
