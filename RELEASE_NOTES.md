# Ostium Server 0.2.15 — Release Notes

Ostium 0.2.15 completes the encrypted backup lifecycle: download, verify, delete,
status overview, restore dry-run and a pre-restore safety snapshot.

## Added

- **Console backup lifecycle**
  - Download the encrypted `.ostb` without entering a password.
  - Verify a backup with its password, or the configured automatic-backup
    password. Verification checks the OSTB1 header, manifest, database SHA256,
    certificate count and optional runtime config.
  - Delete a backup record and its archive together.
  - New backup detail page and backup status card.
- **Status card**: automatic backup state, latest automatic backup, next expected
  run, total count/size, backup disk space, password source and directory.
- **`ostium backup restore --dry-run`**: decrypt and validate without writing the
  database, certificates or runtime configuration.
- **Pre-restore snapshot**: real restores create a `pre-restore` backup first;
  failure aborts before the live database is touched.
- **API**: `POST /api/v1/backups/<id>/verify`.
- **Audit**: `backup.downloaded`, `backup.verified`, `backup.verify_failed`,
  `backup.deleted`, `backup.restored` in addition to existing events.

## Safety

- Backup passwords never enter the database, backup archives, audit details or
  logs.
- The `OSTB1` archive format is unchanged.
- Backup filenames are unique even when multiple backups are created in the same
  second.
- Missing archive files return 404 on download and do not break deletion.
- Path traversal in archive members and backup filenames is rejected.

## Verification

```text
454 passed, 3 skipped
coverage 90.02%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
mkdocs --strict passed
package verify passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.15, revision 32/32
ostium doctor: UDP buffers / Hysteria2 / ALLOWED_HOSTS PASS
pre-upgrade backup created automatically
backup list, console download, verify, delete and restore --dry-run tested
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.15
docker pull ghcr.io/thzxxart/ostium-server:0.2.15
```

## Upgrade

0.2.0–0.2.14 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.15
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.15/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.15` and `:latest`
- GitHub Release: `v0.2.15`
