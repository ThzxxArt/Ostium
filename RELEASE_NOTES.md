# Ostium Server 0.2.16 — Release Notes

Ostium 0.2.16 makes the console/subscription entrypoint observable. A browser
or Clash subscription failure can now be narrowed down to Caddy TLS, the public
HTTPS path, DNS or the user's local proxy path.

## Added

- **`ostium entrypoint check`**
  - validates `public_base_url`;
  - probes Caddy on `127.0.0.1:8443` with the public SNI and certificate
    verification;
  - probes the public HTTPS `/healthz` path through DNS, TLS and Caddy;
  - reports entrypoint certificate expiry.
- **Doctor checks** for `Caddy TLS`, `Public console` and
  `Entrypoint certificate`.
- **System page entrypoint card** with public URL, local TLS, public HTTPS and
  certificate status.
- **Worker alert** `entrypoint_unhealthy` after two consecutive failed checks;
  automatically resolved when the entrypoint recovers.
- **Installer/upgrade warning** when the post-upgrade entrypoint check fails.
- Troubleshooting runbook for "console and subscription both unreachable".

## Behaviour

- Web pages reuse a 30-second cached probe so a broken public path does not slow
  every console request.
- `ostium entrypoint check` and the worker always run fresh probes.
- If `public_base_url` is empty, the check is skipped (SSH tunnel / loopback
  deployment).

## Verification

```text
474 passed, 3 skipped
coverage 90.12%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.16, revision 34/34
pre-upgrade backup created automatically
ostium entrypoint check: PASS
Caddy TLS: 127.0.0.1:8443 with SNI vpn.ostium.cn, HTTP 200
Public HTTPS: 200 in 296 ms
Entrypoint certificate: 76 days remaining
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.16
docker pull ghcr.io/thzxxart/ostium-server:0.2.16
```

## Upgrade

0.2.0–0.2.15 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.16
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.16/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.16` and `:latest`
- GitHub Release: `v0.2.16`
