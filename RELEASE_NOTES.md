# Ostium Server 0.2.19 — Release Notes

Ostium 0.2.19 is a five-item operations iteration: stronger observability, audit
export, offsite-copy retry, user-expiry alerts and an upgrade preflight command.

## Added

1. **Prometheus metrics**
   - backup creation/verification timestamps and verification state;
   - offsite copy configured/last result and total backup bytes;
   - console entrypoint configured/healthy;
   - per-domain certificate expiry timestamps;
   - enabled users expiring within seven days.
2. **Audit export**
   - console CSV/JSON export preserving the current action/actor/target filters;
   - `ostium audit export --format csv|json`.
3. **Automatic offsite-copy retry**
   - failed copies retry with a 30-minute backoff;
   - successful retry resolves `backup_copy_failed`.
4. **User expiry alerts**
   - warning at seven days, critical at one day;
   - automatically resolved when the user is extended or disabled;
   - new "即将到期" users filter.
5. **Upgrade preflight**
   - `ostium preflight` reuses doctor checks;
   - `--json` for automation and `--strict` to fail on warnings.

## Verification

```text
518 passed, 3 skipped
coverage 90.05%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.19, revision 37/37
pre-upgrade backup created automatically
ostium preflight: 22 PASS, 1 WARN, 0 FAIL
metrics: backup / entrypoint / certificate / users_expiring present
audit export: 5 CSV rows exported successfully
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.19
docker pull ghcr.io/thzxxart/ostium-server:0.2.19
```

## Upgrade

0.2.0–0.2.18 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.19
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.19/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.19` and `:latest`
- GitHub Release: `v0.2.19`
