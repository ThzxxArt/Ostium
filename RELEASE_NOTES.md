# Ostium Server 0.2.30 — Release Notes

Ostium 0.2.30 adds dedicated routing rules for GitHub, Google, Hugging Face,
YouTube, NPM, PyPI and Docker Hub, plus service connectivity probes.

## Added

- **Explicit service routing** in Clash and sing-box profiles:
  - GitHub (including `githubusercontent.com`, `githubassets.com`, `ghcr.io`);
  - Google (including `googleapis.com`, `gstatic.com`, `ggpht.com`);
  - Hugging Face (`huggingface.co`, `huggingface.com`, `hf.co`);
  - YouTube (`youtube.com`, `youtu.be`, `ytimg.com`, `googlevideo.com`);
  - NPM (`npmjs.com`, `npmjs.org`, `yarnpkg.com`);
  - PyPI (`pypi.org`, `pythonhosted.org`, `pypa.io`);
  - Docker Hub (`docker.com`, `docker.io`, `dockerhub.com`).
- **Direct Mainland mirrors** in the default `cn-direct` profile:
  `registry.npmmirror.com`, `mirrors.aliyun.com`, `mirrors.cloud.tencent.com`,
  `mirrors.huaweicloud.com`, `hf-mirror.com`, `docker.m.daocloud.io`.
- **Subscription self-check** result `专项服务分流` verifying every service and
  mirror rule in both Clash and sing-box output.
- **`ostium service check`** concurrent HTTPS probe for the seven services with
  human-readable and `--json` output, returning non-zero on failure.
- **API `GET /api/v1/services`** returning the same service probe results.
- Query flag `services=0` / `service_rules=0` to opt out of explicit service
  rules.

## Verification

```text
pytest coverage ≥ 90%
UI Playwright
ruff / format / mypy / djlint / shellcheck
mihomo -t / sing-box check contract tests
mkdocs --strict
package verify
pip-audit
CI / UI / clients+compose E2E
```

## Server verification

The production instance was upgraded in place and all seven probes passed:

```text
healthz / readyz: 200, version 0.2.30, revision 49/49
doctor: 24 PASS, 1 WARN, 0 FAIL
service check: 7/7 reachable
  GitHub 200 / Google 204 / Hugging Face 200 / YouTube 200
  NPM 200 / PyPI 200 / Docker Hub 401
subscription check: 专项服务分流 PASS (7 services / 44 domains / 6 mirrors)
Clash default: 44 explicit service rules; ?services=0 disables them
API GET /api/v1/services: ok=true, count=7
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.30
docker pull ghcr.io/thzxxart/ostium-server:0.2.30
```

## Upgrade

0.2.0–0.2.29 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.30
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.30/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.30` and `:latest`
- GitHub Release: `v0.2.30`
