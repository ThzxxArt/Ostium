# Changelog

All notable changes to Ostium Server are documented here. This project follows
[Semantic Versioning](https://semver.org/).

## 0.2.32 — 2026-12-20

### Added

- Opt-in TLS fragmentation query parameter `fragment` / `tls_fragment`
  (`record` or `full`) for VLESS/Trojan TLS outbounds in sing-box and
  Clash/Mihomo profiles.
- Worker service health monitoring: probes the seven curated services about
  every 15 minutes; two consecutive failures raise `service_unreachable` and
  recovery resolves it.
- Expanded service domain catalog to 52 domains, including Google `.cn`
  service domains (`google.cn`, `googleapis.cn`, `gstatic.cn`), GitHub Copilot /
  GitHub App domains, and NPM CDNs (`unpkg.com`, `jsdelivr.net`, `esm.sh`).

### Fixed

- Google `.cn` service domains no longer fall through to the generic
  `DOMAIN-SUFFIX,cn,DIRECT` rule.
- Service outage detection now runs automatically in the worker instead of
  relying on manual `ostium service check`.

## 0.2.31 — 2026-12-20

### Added

- Dedicated `Services` selector group in Clash and sing-box profiles for the
  seven curated services; defaults to `Auto` and can be switched to `Stable`
  or a specific node independently from the global `Ostium` group.
- Default QUIC fallback: UDP/443 is rejected so HTTP/3 clients fall back to
  TCP HTTP/2; opt out with `quic=0` / `block_quic=0`.
- Server DNS optimistic cache (`dns_optimistic_cache`, default true) with
  `cache_capacity=4096`; stale answers are served while refreshing in the
  background.
- Service self-check now verifies the `Services` group and QUIC fallback rule
  in both Clash and sing-box profiles.
- Service connectivity probes retry transient failures once and suppress noisy
  httpx request logs.

### Fixed

- `ostium service check` no longer prints per-request httpx INFO lines under
  production INFO logging.
- A transient network error during service probing no longer fails the whole
  check immediately.

## 0.2.30 — 2026-12-20

### Added

- Explicit service routing rules in Clash and sing-box profiles for GitHub,
  Google, Hugging Face, YouTube, NPM, PyPI and Docker Hub, ordered before the
  generic `.cn` direct rule and without GeoIP/Geosite databases.
- Direct rules for common non-`.cn` Mainland mirrors
  (`registry.npmmirror.com`, `mirrors.aliyun.com`, `mirrors.cloud.tencent.com`,
  `mirrors.huaweicloud.com`, `hf-mirror.com`, `docker.m.daocloud.io`) in
  `cn-direct` mode.
- Subscription query flag `services=0` / `service_rules=0` to disable the
  explicit service rules.
- Subscription self-check `专项服务分流` verifying service and mirror rules in
  both profiles.
- `ostium service check [--json] [--timeout]` concurrent HTTPS connectivity
  probes for all seven services, and `GET /api/v1/services`.

## 0.2.29 — 2026-12-15

### Added

- Console multi-select bulk actions for users: enable, disable, reset usage,
  rotate subscription token, rotate credentials and delete.
- API `POST /api/v1/users/bulk` with actions, `ids`, `dry_run` and `missing`
  reporting.
- CLI `user bulk --rotate-subscription` and `--rotate-credentials`; CLI, console
  and API now share the same bulk implementation and audit events.
- `quota_exceeded` alert when a user is automatically suspended for exceeding
  the quota.

### Fixed

- Quota alerts (`quota_80`, `quota_90`, `quota_exceeded`) are resolved when a
  user is disabled, deleted, reset, enabled under quota or switched to
  unlimited quota, preventing stale alerts.
- Subscription `If-None-Match` now handles weak validators (`W/`), comma
  separated ETag lists and `*` per RFC 9110.

## 0.2.28 — 2026-12-15

### Added

- Installer TCP acceleration: BBR congestion control, `fq` qdisc, TCP Fast
  Open, `slow_start_after_idle=0`, and raised listen/backlog queues when the
  kernel supports BBR.
- `ostium doctor` "TCP acceleration" check for BBR/fq/TCP Fast Open tuning.
- Server-side tuning settings: `tcp_fast_open`, `sniff_timeout_ms`, and
  `hysteria_ignore_client_bandwidth`; applied to sing-box listeners, direct
  outbound, sniff rule and Hysteria2 inbound.
- Subscription low-latency query flags `tfo=1` and `mux=1` for Clash / sing-box
  profiles (mux applies to Trojan and Shadowsocks 2022 only).

### Fixed

- Protocol sniffing now uses an explicit configurable timeout (default 100 ms)
  instead of sing-box's conservative 300 ms default.

### Security

- Updated Django to 6.1.4 and filelock to 4.6.1 for newly published upstream
  advisories.

## 0.2.27 — 2026-12-02

### Added

- Email alert channel using the existing `OSTIUM_EMAIL_URL` backend, with
  `email_enabled` and `alert_email_to` settings.
- "测试邮件" action on the Settings page; audit `email.tested`.
- Email delivery audit `email.sent` / `email.failed`.
- Backup verification now validates `database.json` as a Django fixture, not
  only its SHA256.

### Fixed

- A backup with a correct checksum but malformed fixture data is now rejected by
  `verify`, console verification and `restore --dry-run`.

## 0.2.26 — 2026-12-02

### Added

- User import update mode (`--update` / console checkbox / API `update`) that
  updates quota, cycle, expiry, note and enabled state without rotating
  credentials.
- `POST /api/v1/users/import` with dry-run and update support.
- Optional `subscription_cache_mode=revalidate`: private client caching with
  ETag and `If-None-Match` 304 responses. Default remains strict `no_store`.
- Subscription cache-mode setting in the console.

### Fixed

- User import only updates fields present in the input, so partial CSV/JSON
  files do not silently reset other attributes.

## 0.2.25 — 2026-12-02

### Added

- Settings page "发送测试 Webhook" button; test result writes `webhook.tested`.
- `ostium cert renew [--dry-run]` root-only certbot wrapper with post-renew sync.
- API-key table shows the last used IP.
- Webhook delivery audit events `webhook.sent` / `webhook.failed`.

### Fixed

- `ostium stats` top users are ranked by total traffic, not uplink only.

## 0.2.24 — 2026-12-02

### Added

- Console user import page with CSV/JSON upload, dry-run preview and result
  summary.
- Backup detail page "复制到异地" action when
  `OSTIUM_BACKUP_COPY_COMMAND` is configured.
- API `GET /api/v1/users/export?fmt=csv|json` with status/query filters.
- API `GET /api/v1/users/{id}/traffic?days=30`.
- API `POST /api/v1/backups/{id}/copy`.

### Fixed

- User import validation is shared between CLI and console so both apply the
  same quota/cycle/expiry/name rules.

## 0.2.23 — 2026-12-02

### Added

- Dashboard "今日线路占比" with per-inbound traffic totals and percentages.
- `ostium stats --days 7 [--json]` for user/inbound traffic summaries and top
  users.
- Per-user traffic export from the user detail page and
  `ostium user traffic <name> --days 30 --format csv|json`.
- Audit event `user.traffic_exported`.

### Fixed

- `InboundTrafficDaily` rows now follow the same traffic retention window as
  user daily traffic and are pruned by the worker.

## 0.2.22 — 2026-12-02

### Added

- `ostium cert status` and a certificates-page renewal panel: certbot timer,
  Caddy entrypoint certificate and line-certificate inventory.
- Doctor check for `certbot.timer`.
- Worker alert `entrypoint_certificate_expiring` when the Caddy certificate has
  ≤14 days remaining.
- Users export now honours the console `status` / `q` filters; CLI export adds
  `--status` and `--query`.

### Fixed

- `ostium_backup_copy_ok` is 0 unless an offsite copy command is currently
  configured and its last run succeeded.
- User bulk filters reuse the console filter logic, so expired/disabled
  semantics stay consistent.

## 0.2.21 — 2026-12-02

### Added

- Per-inbound daily traffic accounting (`InboundTrafficDaily`) sampled from the
  sing-box V2Ray API every 60 seconds.
- Inbounds page shows today and 30-day traffic for each protocol.
- `GET /api/v1/stats/inbounds?days=30` and `today_by_inbound` in the overview.
- Prometheus gauge `ostium_inbound_traffic_bytes{kind,direction}`.
- Database migration `proxy.0003_inboundtrafficdaily`.

### Changed

- Worker shutdown flushes pending inbound traffic together with user traffic.

## 0.2.20 — 2026-12-02

### Added

- Console API-key management: create scoped read/write keys, show the secret
  once, revoke, and inspect last use.
- User inventory export as CSV or JSON from the console and
  `ostium user export`.
- `ostium user import` for CSV/JSON exports with `--dry-run`; imported users get
  fresh credentials and existing names are skipped.
- `ostium user bulk` for enabling, disabling, resetting usage or deleting users
  by status, with `--dry-run` and `--yes` protection for deletion.

### Security

- User exports exclude UUIDs, passwords and subscription tokens.
- API-key plaintext is never written to audit details or logs.
- Bulk deletion requires `--yes`.

## 0.2.19 — 2026-12-02

### Added

- Prometheus metrics for backup age/verification/copy state, entrypoint health,
  certificate expiry and users expiring within seven days.
- Audit export as CSV or JSON from the console and via
  `ostium audit export ...`; exports are themselves audited.
- `ostium preflight` for upgrade readiness, with `--json` and `--strict`.
- Automatic retry of failed offsite backup copies with a 30-minute backoff.
- Worker alerts for enabled users expiring within seven days; the users page
  adds an "expiring" filter.

### Changed

- The console audit page exposes CSV/JSON export buttons that preserve the
  current filters.

## 0.2.18 — 2026-12-02

### Added

- Optional offsite copy hook via `OSTIUM_BACKUP_COPY_COMMAND`. `{file}` is
  replaced with the new automatic backup path; the command runs without a shell.
- `ostium backup copy <path>` for manual offsite copies.
- Audit events `backup.copied` / `backup.copy_failed`; alert
  `backup_copy_failed` when a configured copy fails.
- System backup card shows whether offsite copy is configured and the latest
  result; doctor adds an `Offsite copy` check.
- rclone/object-storage configuration guidance and env-file examples.

### Changed

- Automatic backups are copied offsite only after creation and verification
  succeed.
- Copy commands have a 300-second timeout; stdout/stderr are not written to
  audit details.

## 0.2.17 — 2026-12-02

### Added

- Every automatic backup is verified immediately after creation; unreadable
  archives write `backup.verify_failed` and raise a critical alert.
- The worker re-verifies the latest automatic backup when it has not been
  verified in 24 hours.
- New alerts: `backup_stale`, `backup_missing` and `backup_verify_failed`.
- `ostium backup verify <path>` decrypts and validates a backup without changing
  state, and records the result in the audit log.
- System backup card shows the last automatic verification; doctor adds
  `Automatic backups` and `Backup verification` checks.

### Changed

- The backup status card now surfaces stale, missing and failed-verification
  states instead of only showing file metadata.

## 0.2.16 — 2026-12-02

### Added

- `ostium entrypoint check` validates `public_base_url`, Caddy TLS on loopback
  with the public SNI, the public HTTPS `/healthz` path and entrypoint
  certificate expiry.
- `ostium doctor` now reports `Caddy TLS`, `Public console` and
  `Entrypoint certificate`.
- The system page adds an entrypoint status card and the worker raises
  `entrypoint_unhealthy` after two consecutive failed checks.
- Installation/upgrade runs the entrypoint check and warns when Caddy or the
  public URL is unhealthy.
- Troubleshooting docs for "console and subscription both unreachable".

### Changed

- Entrypoint probes are cached for 30 seconds for web pages; CLI and worker
  probes always run fresh.

## 0.2.15 — 2026-11-30

### Added

- Console backup details with download, password-based verification, and delete
  actions. Verification decrypts and checks the OSTB1 header, manifest,
  database SHA256, certificate count and optional runtime config without
  touching live state.
- Backup status card on the system page: automatic backup state, latest run,
  next expected run, total count/size, backup disk space, password source and
  directory.
- `ostium backup restore --dry-run` validates a backup without writing the
  database, certificates or runtime configuration.
- Real restores now create a `pre-restore` safety snapshot first; snapshot
  failure aborts the restore.
- API `POST /api/v1/backups/<id>/verify`.
- Audit events `backup.downloaded`, `backup.verified`, `backup.verify_failed`,
  `backup.deleted` and `backup.restored`.

### Changed

- Backup filenames are unique even when multiple backups are created in the
  same second.
- Backup path resolution rejects traversal and missing archive files return
  404 instead of a server error.

## 0.2.14 — 2026-11-19

### Fixed

- The installer/upgrade pre-flight backup now also accepts the password file
  created by Settings → 自动备份密码, not only `OSTIUM_BACKUP_PASSWORD`. Users
  who configured backups in the console no longer skip the pre-upgrade backup.

## 0.2.13 — 2026-11-19

### Added

- Installer/upgrade now tunes `net.core.rmem_max` and `wmem_max` to at least
  16 MiB and persists them in `/etc/sysctl.d/99-ostium-udp.conf`.
- `ostium doctor` reports UDP buffer size and Hysteria2 health.
- Clash subscriptions add a TCP-only `Stable` fallback group; sing-box adds a
  matching `Stable` selector.
- Automatic backups write `backup.created` / `backup.failed` audit events.
- Hysteria2/UDP troubleshooting documentation and Stable-group guidance.

### Fixed

- Doctor's missing-TOTP branch no longer passes an extra argument to `Check`.

## 0.2.12 — 2026-11-19

### Added

- **线路健康** page: per-inbound port listening, certificate, key and obfs
  checks, with actionable fixes.
- `ostium inbound check [--json]` and `ostium inbound randomize-port` /
  `ostium inbound rotate-camouflage`.
- Console actions to move a single inbound to a random high port and to rotate
  the VLESS Reality camouflage target.
- Worker alert `inbound_unhealthy` when an enabled inbound port is not
  listening, resolved automatically when it recovers.
- Anti-blocking guidance: Hysteria2 salamander, high-port rotation, Reality
  SNI rotation and multi-line fallback.

### Changed

- Inbound action buttons wrap correctly on mobile.
- CLI and console actions mark the configuration dirty and require clients to
  refresh subscriptions after port/SNI changes.

## 0.2.11 — 2026-11-19

### Added

- The settings page can now set the automatic-backup password. It is written
  to `secrets/backup-password` with mode 0600 and is never stored in the
  database or included in a backup archive.
- `OSTIUM_BACKUP_PASSWORD` still takes precedence over the page password.
- The settings page shows whether the password comes from the environment, the
  page file, or is not configured, and can clear only the page-managed file.
- Manual backup form labels and help text are now Chinese.

### Changed

- Automatic backups, `ostium backup create`, and the backup API fall back to
  the page password file when the environment variable is absent.
- Dashboard onboarding marks backup as ready when either password source is set
  and automatic backup is enabled.

## 0.2.10 — 2026-11-19

### Added

- Real-client E2E matrix: Mihomo (all four inbounds), sing-box (all four) and
  Xray (VLESS Reality, Trojan, SS2022). It starts a local server, local Reality
  TLS target and real clients, then asserts real egress through `example.com`.
- `ProfileOptions` policy object for subscription profiles, with client-owned
  DNS, minimal Clash settings and optional opt-in DNS/GeoIP variants.
- `ostium subscription check --user <name>` plus a console **订阅兼容性自检**
  page. Checks profile structure and runs `mihomo -t` / `sing-box check` /
  `xray -test` when the binaries are available.
- First-deploy checklist on the dashboard: users, inbounds, certificate,
  backup, webhook and TOTP.
- Client compatibility documentation, DNS troubleshooting and E2E instructions.

### Changed

- Clash profiles contain only `proxies`, `proxy-groups` and `rules` by default.
- Added `tests/e2e` CI job for the real-client matrix.

## 0.2.9 — 2026-11-19

### Fixed

- Clash / Mihomo profiles no longer embed a `dns` section. Clash Verge Rev was
  disabling its own DNS override when importing the profile, then using the
  hard-coded `https://1.1.1.1/dns-query` resolver. On networks where that DoH is
  unreachable, every domain lookup failed and all inbounds appeared unusable.
- Clash profiles now contain only proxies, proxy groups and rules. Client-owned
  settings (`mixed-port`, `allow-lan`, `bind-address`, `mode`, `log-level`,
  `ipv6`) are no longer overridden.
- Removed the `GEOIP,CN,DIRECT` rule so profiles do not require an external
  MMDB database. `DOMAIN-SUFFIX,cn,DIRECT` keeps Chinese domains direct without
  any external data.
- The sing-box profile likewise no longer forces DoH or
  `default_domain_resolver`; it uses the client/system resolver.
- Added regression tests that both profiles omit DNS configuration, client
  settings, GeoIP rules, and `1.1.1.1`.
- Verified real connectivity through Mihomo (all four inbounds), sing-box (all
  four) and Xray (VLESS Reality, Trojan, SS2022).

## 0.2.8 — 2026-11-19

### Fixed

- Full subscription and single-node URLs no longer get clipped by
  `text-overflow: ellipsis` or the subscription panel's `overflow: hidden`.
  They wrap at any character, remain fully visible, and can be selected with
  one click.
- Each full URL now has an inline **复制** button. Clipboard writes fall back to
  the legacy copy path when the async Clipboard API is denied, instead of
  failing silently.
- Grid and flex children can shrink below their content width, preventing long
  links from pushing panels past the viewport.

## 0.2.7 — 2026-11-19

### Fixed

- Console pages no longer link to Django Admin. The following are now native
  Aurora pages or actions:
  - **新增用户** (`/users/new/`) with quota, quota cycle, expiry, note and
    enabled state;
  - user editing remains on the console user detail page;
  - certificate management stays on `/certificates/`;
  - inbound editing stays on `/inbounds/`;
  - audit filtering stays on `/audit/`.
- The Django Admin navigation and user menu entries were removed from the
  console shell and command palette.
- Django Admin is now labelled **Ostium 应急管理** and clearly states that
  normal operations belong in the Aurora console.
- Console eyebrow labels and remaining visible form headings are Chinese.
- New users created from the console now persist `expires_at` correctly.

## 0.2.6 — 2026-11-19

### Fixed

- The installer now imports already-existing certbot certificates during
  install and upgrade, instead of waiting for the next renewal hook.
- The certificates page has a **同步 certbot** action for staged certificates.
- Inbound TLS certificate selectors link to certificate management/import and
  immediately list synced certificates.
- Certificate import supports three input modes: file upload, selecting a
  staged server certificate directory, and pasting PEM. Domain is optional and
  auto-detected from the certificate.

## 0.2.5 — 2026-11-19

### Fixed

- The console settings page now resolves bound form fields instead of rendering
  `<django.forms.fields.CharField object ...>`, uses Chinese labels/help text,
  and no longer has a sticky save bar overlaying fields.
- Certificate import moved from a broken Django admin page to a first-class
  Aurora console page at `/certificates/import/`, with Chinese labels and the
  same layout as the rest of the console.
- The system page now explains configuration revisions in plain language
  (`配置应用状态`, `已同步/等待应用`, internal revision number) instead of two raw
  numbers labelled “expected/applied version”.
- Swagger UI is served from `drf-spectacular-sidecar` with a CSP nonce, so
  `/api/docs` renders instead of a blank page.
- Django Admin app groups use Chinese names; user quota fields display
  human-readable values such as `100.0 GiB` instead of raw bytes; protocol
  validation messages are Chinese.
- Added full-page screenshots and automated checks for settings, system,
  certificates, users, subscriptions, inbounds, connections, logs, jobs, audit,
  user detail, admin index/changelists, certificate import and API docs.

## 0.2.4 — 2026-11-19

### Fixed

- Production `SECURE_REDIRECT_EXEMPT` patterns now omit the leading slash,
  matching how Django strips the path before matching. `/healthz`, `/readyz`
  and `/metrics` no longer return 301 on the loopback listener.

## 0.2.3 — 2026-11-19

### Fixed

- `ostium web` now resolves `gunicorn` next to the running venv Python before
  falling back to `PATH`. This fixes systemd startup
  (`CommandError: gunicorn is not installed in this environment`) when the
  console script is invoked by absolute path.

## 0.2.2 — 2026-11-19

### Fixed

- The installer now uses immutable GitHub Release assets by default: the wheel,
  sdist (for systemd/Caddy/certbot files), prebuilt sing-box and `SHA256SUMS`.
  Source checkout/build is only used with `--from-source`.
- Removed the Chart.js `sourceMappingURL` comment from the vendored bundle and
  moved the Tailwind source stylesheet out of `static/`. Production
  `collectstatic` with `CompressedManifestStaticFilesStorage` now succeeds.
- Added a CI regression test that runs `collectstatic` with the real manifest
  storage backend.

## 0.2.1 — 2026-11-18

### Fixed

- The installer now forces uv to use a managed Python under `/opt/ostium/python`
  and keeps uv executable links out of `/root/.local/bin`. This fixes
  `runuser: failed to execute /opt/ostium/venv/bin/python: Permission denied`
  on hosts where root's `PATH` already contained an unmanaged Python 3.14.
- Existing venvs that resolve outside `/opt/ostium/python` are detected and
  rebuilt automatically during install/upgrade.
- venv and managed Python permissions are normalized so the `ostium` service
  user can execute them.

No database schema changes; 0.2.0 installations can upgrade in place.

## 0.2.0 — 2026-11-18

### Added

- Django 6.1 control plane with Unfold admin and the Aurora Server Console.
- VLESS Reality, Hysteria2, Trojan and Shadowsocks 2022 inbounds.
- Standard subscriptions: Base64 URI, Clash/Mihomo YAML, sing-box JSON, plain URI.
- Worker that supervises a pinned sing-box binary, validates configuration with
  `sing-box check`, applies atomically and rolls back on failure.
- V2Ray gRPC traffic accounting, quota enforcement, monthly rollover, daily history.
- TOTP, recovery codes, login lockout, API keys with scopes, audit trail.
- Encrypted backups, certbot synchronisation, doctor and redacted diagnostics.
- systemd units, Docker Compose, installer, release scripts and CI.
- Aurora design system with dark/light themes, responsive layouts and WCAG 2.2 AA targets.

### Changed

- The project is server-only. There is no client, SPA, TUN or system proxy.
- TLS is handled by certbot and Caddy; the built-in ACME implementation is gone.
- The API is a new `/api/v1` contract with RFC 9457 errors.

### Removed

- FastAPI, SQLAlchemy, Alembic, Typer, the custom core API and the Vue SPA.
- Windows, macOS, DEB, AppImage, DMG and PyInstaller packaging.
- All 0.1.x data migration, compatibility and upgrade paths.

> 0.1.x installations are not supported by this release. Install fresh and
> recreate users, certificates and subscriptions.
