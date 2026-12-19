# 监控

## 端点

| 端点 | 用途 |
|---|---|
| `/healthz` | 进程存活，始终 200 |
| `/readyz` | DB + worker 心跳 + sing-box 状态 |
| `/metrics` | Prometheus 指标 |
| `/health/` | django-health-check（DB/cache/storage） |

`/readyz` 在数据库不可用时返回 503；worker/sing-box 异常时返回 200 + `degraded`，
便于区分“进程挂了”和“数据面降级”。Caddy 只允许本机访问 `/metrics`、
`/readyz` 与 `/health/`；Prometheus 应直接抓取 `127.0.0.1:8000`。

## Prometheus 指标

```text
ostium_worker_alive
ostium_singbox_running
ostium_active_users
ostium_online_users
ostium_unacknowledged_alerts
ostium_disk_free_bytes
ostium_backup_last_created_timestamp
ostium_backup_last_verified_timestamp
ostium_backup_verify_ok
ostium_backup_copy_configured
ostium_backup_copy_ok
ostium_backup_total_bytes
ostium_entrypoint_configured
ostium_entrypoint_ok
ostium_certificate_expires_seconds{domain="..."}
ostium_users_expiring_7d
ostium_inbound_traffic_bytes{kind="...",direction="..."}
```

示例抓取配置：

```yaml
scrape_configs:
  - job_name: ostium
    static_configs:
      - targets: ["127.0.0.1:8000"]
    metrics_path: /metrics
```

## 入口检查

`ostium entrypoint check` 会做三层检查：

```text
public_base_url 配置
   |
Caddy 8443 本机回环 + SNI + 证书
   |
公网 DNS + TLS + /healthz
```

worker 每 5 分钟执行一次；连续两次失败后触发 `entrypoint_unhealthy` 告警，
恢复后自动解除。系统页的「入口状态」卡和 `ostium doctor` 使用同一套探测结果。

如果服务器侧检查通过但用户仍打不开，问题通常在本地 DNS、Clash/TUN 路由或
运营商链路，而不是 Caddy。

## 审计事件

备份生命周期会写入审计：

```text
backup.created          手动/自动/升级前/恢复前快照已创建
backup.downloaded       管理员从控制台下载 .ostb
backup.verified         备份解密与 SHA256 校验通过
backup.verify_failed    密码错误、文件损坏或 manifest 校验失败
backup.deleted          记录与磁盘文件已删除
backup.restored         正式恢复完成
backup.copied           异地复制命令执行成功
backup.copy_failed      异地复制命令执行失败
backup.failed           自动备份或恢复前快照失败
webhook.sent            Webhook 告警发送成功
webhook.failed          Webhook 告警发送失败
webhook.tested          设置页测试 Webhook 已执行
email.sent              邮件告警发送成功
email.failed            邮件告警发送失败
email.tested            设置页测试邮件已执行
certificate.renewed     cert renew 已执行
```

`backup.downloaded`、`backup.verified`、`backup.verify_failed` 由控制台/API
在请求上下文中记录；自动备份由 worker 记录。审计 detail 不包含密码、token、
UUID 或证书私钥。

「审计」页可以按 action、actor、target 过滤，不再只依赖「系统 → 最近备份」。
备份状态卡还会显示最近自动备份、下一次预计时间、总量、磁盘空间和密码来源。

## 告警码

| code | 含义 |
|---|---|
| `worker_down` | worker 心跳超时 |
| `singbox_down` | sing-box 未运行 |
| `config_apply_failed` | 配置生成/校验/启动失败 |
| `stats_unavailable` | V2Ray 统计超过 5 分钟不可用 |
| `certificate_expiring` | 证书 ≤30 天 |
| `certificate_expired` | 证书已过期 |
| `disk_low` | 数据盘 <1 GiB |
| `entrypoint_unhealthy` | Caddy 8443 或公网 HTTPS 入口连续两次检查失败 |
| `entrypoint_certificate_expiring` | Caddy 入口证书 ≤14 天或已过期 |
| `backup_stale` | 最新自动备份超过 30 小时 |
| `backup_missing` | 最新自动备份记录存在但文件丢失 |
| `backup_verify_failed` | 最新自动备份无法解密或校验失败 |
| `backup_copy_failed` | 配置了异地复制命令，但最近一次执行失败 |
| `user_expiring` | 启用中的用户将在 7 天内到期；1 天内为 critical |
| `inbound_unhealthy` | 已启用线路端口未监听或配置异常 |
| `backup.created` | 审计事件：自动备份已创建 |
| `backup.failed` | 审计事件：自动备份失败 |
| `quota_80` / `quota_90` | 用户配额阈值 |
| `quota_exceeded` | 用户超过配额并被自动停用；重置流量/启用/删除后解除 |
| `service_unreachable` | 七个专项服务探测连续两次失败；恢复后自动解除 |
| `backup_failed` | 自动备份失败 |
| `dns_fallback` | DoH 失败回退 UDP |

告警在控制台总览与「系统」页展示；可在 API/Admin 确认。禁用、解除配额限制、
重置流量、调高配额或删除用户时，对应的 `quota_80` / `quota_90` /
`quota_exceeded` 告警会自动解除，不会留下过期告警。

worker 约每 15 分钟并发探测 GitHub、Google、Hugging Face、YouTube、NPM、
PyPI、Docker Hub 的代表性 HTTPS 端点（转义见
[防封禁](anti-blocking.md)）。单个服务连续两次探测失败才触发
`service_unreachable`，恢复后自动解除；也可手动运行
`ostium service check` 或 `GET /api/v1/services`。

## 邮件告警

Django 邮件后端通过环境变量配置：

```bash
OSTIUM_EMAIL_URL=smtp://user:password@smtp.example.com:587/?tls=True
OSTIUM_EMAIL_FROM=ostium@example.com
```

控制台「设置 → 通知」：

- 启用 `email_enabled`；
- 填写逗号分隔的 `alert_email_to`；
- 「测试邮件」按钮使用已保存配置发送一次。

发送成功/失败写 `email.sent` / `email.failed`；测试写 `email.tested`。

## Webhook

设置 `webhook_url` 与 `webhook_secret`。请求体 JSON，HMAC-SHA256 签名放在
`X-Ostium-Signature`（`sha256=<hex>`）。只允许 HTTPS，发送前解析目标并拒绝
私网、回环、link-local、CGNAT、metadata 与保留地址；最多重试 3 次。
告警确认后不会因周期性重复触发而重新打开；恢复后再次出现会重新通知。

## 日志

- 应用：`/var/lib/ostium/logs/ostium.log`（同时输出到 journald）。
- 数据面：`/var/lib/ostium/logs/sing-box.log`。
- 控制台「日志」最多读取 2 MiB 尾部；下载按钮导出当前内容。
- 诊断包自动脱敏。

```bash
journalctl -u ostium-worker -f
tail -f /var/lib/ostium/logs/sing-box.log
```
