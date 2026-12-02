# 证书

Hysteria2 与 Trojan 需要 TLS 证书。Ostium 不内置 ACME；证书由 certbot 或你手动提供。

## 手动导入

控制台「证书 → 导入」，或：

```bash
ostium cert import \
  --domain vpn.example.com \
  --cert /path/fullchain.pem \
  --key /path/privkey.pem
```

导入时会校验：

- PEM 格式；
- 私钥与证书公钥匹配；
- 证书 SAN/CN 覆盖域名；
- 证书未过期；
- 文件写入 `certs/<domain>/`，权限 0600。

## certbot

安装器（`--with-caddy`）会申请证书并安装 deploy hook。
手动配置：

```bash
certbot certonly --webroot -w /var/www/certbot -d vpn.example.com

cat >/etc/letsencrypt/renewal-hooks/deploy/ostium.sh <<'EOF'
#!/bin/sh
runuser -u ostium -- /usr/local/bin/ostium cert sync --dir /etc/letsencrypt/live
EOF
chmod +x /etc/letsencrypt/renewal-hooks/deploy/ostium.sh
```

`cert sync` 会递归查找 `fullchain.pem` + `privkey.pem`，导入并触发配置更新。

## 自签证书

```bash
ostium cert self-signed --domain test.local --days 365
```

自签证书适合内网测试。订阅会尽量包含 `pinSHA256`，但不同客户端支持不一致；
生产环境请使用可信证书。

## 续期状态

```bash
ostium cert status
ostium cert status --json
```

输出：

- `certbot.timer` 是否活跃；
- Caddy 控制台入口证书剩余天数；
- 线路证书总数、30 天内到期数、已过期数。

控制台「证书」页顶部也显示同一组状态；`ostium doctor` 在
`certbot.timer` 未运行时给出 WARN，worker 在 Caddy 入口证书 ≤14 天时触发
`entrypoint_certificate_expiring` 告警。

Docker 或非 systemd 环境无法读取 timer，会显示“systemd 不可用”，需要由外部
cron/证书管理器负责续期。

## 手动续期

```bash
sudo /opt/ostium/venv/bin/ostium cert renew --dry-run
sudo /opt/ostium/venv/bin/ostium cert renew
```

- 必须 root 运行，certbot 才能绑定 80 并更新证书；
- 成功后会执行 `cert sync`；
- `--dry-run` 不写入证书；
- 生产环境仍建议由 `certbot.timer` 自动续期，本命令用于验证或手动补救。

## 到期

- ≤30 天：总览与证书页告警。
- 过期：配置生成失败，worker 保留旧配置。
- 证书被线路使用时不能删除。

## 校验

```bash
ostium cert list
ostium doctor
```
