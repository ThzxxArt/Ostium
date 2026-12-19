# Ostium Server 0.2.31 — Release Notes

Ostium 0.2.31 focuses on stability and speed for GitHub, Google, Hugging Face,
YouTube, NPM, PyPI and Docker Hub.

## Added

- **Dedicated `Services` group** in Clash and sing-box profiles:
  - defaults to `Auto`;
  - can be switched to `Stable` or any node independently from the global
    `Ostium` group;
  - service rules now route to `Services`.
- **QUIC fallback enabled by default**:
  - rejects UDP/443 so browsers and download clients fall back from HTTP/3 to
    TCP HTTP/2;
  - opt out with `quic=0` / `block_quic=0`.
- **Server DNS optimistic cache** (`dns_optimistic_cache`, default true) with
  `cache_capacity=4096`: expired entries are returned immediately while the
  cache refreshes in the background.
- **Service self-check** verifies the `Services` group and QUIC fallback rule
  in both Clash and sing-box output.
- **Service probes retry once** on transient network/status failures and no
  longer emit noisy httpx INFO logs.

## Fixed

- `ostium service check` output is clean under production INFO logging.
- A single transient probe failure no longer fails the check immediately.

## Verification

```text
622 passed, 3 skipped
coverage 90.21%
UI 9 passed
ruff / format / mypy / djlint / shellcheck passed
mihomo -t / sing-box check contract tests passed
mkdocs --strict passed
package verify passed
pip-audit passed
CI / UI / clients+compose E2E
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.31, revision 50/50
doctor: 24 PASS, 1 WARN, 0 FAIL
runtime DNS: cache_capacity=4096, optimistic=true
ostium service check: 7/7 reachable, zero httpx INFO lines
subscription check: 专项服务分流 PASS (Services group + QUIC fallback)
Clash groups: Ostium, Services, Auto, Stable
quic=0 opt-out verified in both Clash and sing-box profiles
API GET /api/v1/services: ok=true, count=7
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.31
docker pull ghcr.io/thzxxart/ostium-server:0.2.31
```

## Upgrade

0.2.0–0.2.30 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.31
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.31/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.31` and `:latest`
- GitHub Release: `v0.2.31`
