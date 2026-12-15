# Ostium Server 0.2.28 — Release Notes

Ostium 0.2.28 focuses on network speed: kernel TCP acceleration, sing-box
data-plane tuning, and opt-in low-latency subscription profiles.

## Added

- **Kernel TCP acceleration** (installer, install and upgrade)
  - BBR congestion control + `fq` qdisc when the kernel supports BBR;
  - TCP Fast Open, `tcp_slow_start_after_idle=0`;
  - raised `somaxconn` / `netdev_max_backlog` without lowering existing values;
  - `/etc/sysctl.d/99-ostium-network.conf`.
- **`ostium doctor` TCP acceleration check** for BBR/fq/TCP Fast Open state.
- **Data-plane tuning settings**
  - `tcp_fast_open` (default true) on TCP listeners, direct outbound and
    generated client profiles;
  - `sniff_timeout_ms` (default 100, range 20–1000);
  - `hysteria_ignore_client_bandwidth` (opt-in BBR for Hysteria2).
- **Subscription low-latency flags**
  - `?tfo=1` / `?tcp_fast_open=1` enables TCP Fast Open for TCP nodes;
  - `?mux=1` / `?multiplex=1` enables h2mux multiplexing for Trojan and
    Shadowsocks 2022 (skipped for XTLS Vision and Hysteria2).

## Fixed

- Protocol sniffing no longer uses sing-box's conservative 300 ms default;
  it now honors the configurable timeout (100 ms by default).

## Security

- Updated Django to 6.1.4 and filelock to 4.6.1 for newly published upstream
  advisories.

## Verification

```text
601 passed, 3 skipped
coverage 90.09%
UI 8 passed
ruff / format / mypy / djlint / shellcheck passed
mkdocs --strict passed
package verify passed
pip-audit passed
CI / UI / clients+compose E2E
```

## Server verification

The production instance was upgraded in place and verified:

```text
healthz / readyz: 200, version 0.2.28, revision 47/47
kernel: bbr + fq + tcp_fastopen=3 + slow_start_after_idle=0
doctor: 24 PASS, 1 WARN, 0 FAIL; TCP acceleration PASS
runtime config: tcp_fast_open=true, sniff timeout 100ms
subscription ?tfo=1&mux=1: applied; default profile unchanged
```

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- --domain vpn.example.com --with-caddy
```

```bash
pip install ostium-ctl==0.2.28
docker pull ghcr.io/thzxxart/ostium-server:0.2.28
```

## Upgrade

0.2.0–0.2.27 can upgrade in place:

```bash
curl -fsSL https://raw.githubusercontent.com/ThzxxArt/Ostium/main/install.sh \
  | sudo bash -s -- upgrade --version 0.2.28
```

## Published channels

- PyPI: https://pypi.org/project/ostium-ctl/0.2.28/
- GHCR: `ghcr.io/thzxxart/ostium-server:0.2.28` and `:latest`
- GitHub Release: `v0.2.28`
