# Ostium Server

Ostium 0.2.32 是一个 **Linux 单机、单管理员、私人代理服务端**。
它把管理面（Django + Aurora Console）和数据面（sing-box）放在同一台主机上，
对外只暴露一条标准订阅链接和代理端口。

## 它是什么

- 四条线路：VLESS Reality、Hysteria2、Trojan、Shadowsocks 2022。
- 四种标准订阅：Base64 URI、Clash/Mihomo YAML、sing-box JSON、纯 URI。
- 现代管理控制台：实时状态、流量图、配额环、连接、证书、日志、任务、审计。
- 单二进制数据面：worker 直接监督 pinned sing-box，没有自研 core API。
- 默认安全：管理面只监听 `127.0.0.1:8000`，公网访问要求 TLS + TOTP。

## 它不是什么

- 不是桌面/手机客户端，不包含 TUN、系统代理、kill switch。
- 不是多节点编排、CDN、多租户或 RBAC 平台。
- 不读取或迁移 0.1.x 的数据库、配置、证书、token。
- 不提供私有订阅格式；客户端只使用通用标准。

## 30 秒了解

```text
浏览器 -> Caddy(8443, TLS) -> Django(127.0.0.1:8000) -> SQLite/PostgreSQL
                                                   |
                                             worker -> sing-box(443)
                                                   |
客户端 -> /sub/<token> -> 标准订阅 -> sing-box 客户端 -> 443 -> 出口
```

## 下一步

- [快速开始](getting-started.md)：从源码启动一个开发实例。
- [从零部署教程](tutorials/from-zero.md)：systemd + Caddy、Docker + Caddy、SSH 隧道。
- [安装](installation.md)：systemd 或 Docker Compose。
- [订阅](subscriptions.md)：把链接导入 v2rayN、Clash Verge、sing-box。
- [安全](security.md)：公网暴露前的检查清单。

## 质量记录

- [0.2.32 专项服务防封禁与服务告警](review/0.2.32-service-anti-blocking.md)
- [0.2.31 专项服务稳定性与速度优化](review/0.2.31-service-stability.md)
- [0.2.30 专项服务分流与连通性自检](review/0.2.30-service-routing.md)
- [0.2.29 批量用户管理与配额告警](review/0.2.29-bulk-users-quota-alerts.md)
- [0.2.28 网络加速与订阅调优](review/0.2.28-network-speed.md)
- [0.2.27 邮件告警与备份校验](review/0.2.27-email-and-backup-fixture.md)
- [0.2.26 导入更新与订阅缓存](review/0.2.26-import-update-sub-cache.md)
- [0.2.25 告警可测试性与证书续期](review/0.2.25-webhook-cert-renew.md)
- [0.2.24 控制台与 API 操作闭环](review/0.2.24-console-api-parity.md)
- [0.2.23 统计闭环](review/0.2.23-traffic-loop.md)
- [0.2.22 证书续期与修复](review/0.2.22-cert-renewal-and-fixes.md)
- [0.2.21 线路流量洞察](review/0.2.21-inbound-traffic.md)
- [0.2.20 管理面效率](review/0.2.20-admin-efficiency.md)
- [0.2.19 五项核心运维迭代](review/0.2.19-five-features.md)
- [0.2.18 异地备份复制](review/0.2.18-offsite-copy.md)
- [0.2.17 备份可靠性闭环](review/0.2.17-backup-assurance.md)
- [0.2.16 入口可达性自检](review/0.2.16-entrypoint-health.md)
- [0.2.15 备份与恢复闭环](review/0.2.15-backup-lifecycle.md)
- [0.2.13 UDP 稳定性](review/0.2.13-udp-stability.md)
- [0.2.12 线路稳定性与防封禁](review/0.2.12-line-hardening.md)
- [0.2.11 页面备份密码](review/0.2.11-backup-password.md)
- [0.2.10 客户端兼容性](review/0.2.10-client-compatibility.md)
- [0.2.0 发布前验收矩阵](review/0.2.0-pre-release-audit.md)
- [0.2.0 发布前全量回归](review/0.2.0-pre-release-regression.md)
- [0.2.0 完成度审计（历史）](review/0.2.0-completion-audit.md)
- [0.2.0 全量回归报告（历史）](review/0.2.0-regression-report.md)

## 版本与许可

当前版本 `0.2.32`，AGPL-3.0-or-later。旧版本只存在于 git 历史与 `v0.1.12` tag。
