# Ostium Server 0.2.32 — Release Notes

Ostium 0.2.32 continues anti-blocking, stability and speed work for GitHub,
Google, Hugging Face, YouTube, NPM, PyPI and Docker Hub.

## Added

- **Opt-in TLS fragmentation** for VLESS/Trojan TLS outbounds:
  - `fragment=record` (recommended first try; sing-box `record_fragment`,
    Mihomo `fragment: true`);
  - `fragment=full` (sing-box TCP-level TLS handshake fragmentation);
  - aliases: `tls_fragment`, `fragment=1|true|off|0`.
- **Worker service health monitoring**:
  - probes the seven curated services about every 15 minutes;
  - two consecutive failures raise `service_unreachable`;
  - recovery resolves the alert automatically;
  - alerts flow through the existing Webhook/email notification channels.
- **Expanded service catalog** to 52 domains:
  - Google `.cn` service domains: `google.cn`, `googleapis.cn`, `gstatic.cn`;
  - GitHub: `githubapp.com`, `githubcopilot.com`;
  - NPM CDNs: `unpkg.com`, `jsdelivr.net`, `esm.sh`.

## Fixed

- Google `.cn` service domains no longer get matched by the generic
  `DOMAIN-SUFFIX,cn,DIRECT` rule.
- Service outage detection is now automatic in the worker instead of only
  manual via `ostium service check`.

## Verification

```text
625 passed, 3 skipped
coverage 90.23%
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
healthz / readyz: 200, version 0.2.32, revision 51/51
doctor: 24 PASS, 1 WARN, 0 FAIL
ostium service check: 7/7 reachable
subscription check: 专项服务分流 PASS (7 services / 52 domains / 6 mirrors)
sing-box fragment=record: record_fragment=true
Clash fragment=full: fragment=true
GET /api/v1/services: ok=true, count=7
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.32
docker pull ghcr.io/thzxxart/ostium-server:0.2.32
```

## Upgrade

0.2.0–0.2.31 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.32
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.32/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.32` and `:latest`
- GitHub Release: `v0.2.32`
