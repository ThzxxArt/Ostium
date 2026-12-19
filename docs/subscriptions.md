# 订阅

Ostium 只提供通用标准订阅，不使用私有格式。

## 链接

```text
/sub/<token>                  Base64 URI（默认）
/sub/<token>?target=uri       纯 URI
/sub/<token>?target=clash     Clash / Mihomo YAML
/sub/<token>?target=singbox   sing-box 完整配置

/sub/<token>/v2ray            同默认
/sub/<token>/clash            同 Clash
/sub/<token>/singbox          同 sing-box
```

别名：`format=`、`flag=` 等价 `target=`；`base64` 等价默认；
`sing-box` 等价 `singbox`；`clash-meta`/`clash.meta` 等价 `clash`。

## 低延迟参数

仅 Clash / sing-box 订阅生效，可附加在查询参数中：

- `tfo=1`（别名 `tcp_fast_open=1`）：为 TCP 节点启用 TCP Fast Open；
- `mux=1`（别名 `multiplex=1`）：为 Trojan / Shadowsocks 2022 启用 h2mux 多路复用。

```text
/sub/<token>?target=singbox&tfo=1&mux=1
/sub/<token>/clash?tfo=1&mux=1
```

VLESS XTLS Vision 与 Hysteria2 不启用 mux；Hysteria2 是 UDP，不启用 TFO。
不追加参数时订阅内容保持原样。

## 专项服务分流

Clash / sing-box 默认包含以下服务的显式域名规则（`DOMAIN-SUFFIX` /
`domain_suffix`），保证它们走独立的 `Services` 代理组（默认 `Auto`，也可在
客户端里单独选择 `Stable` 或某个节点），且不依赖 GeoIP / Geosite 数据库：

| 服务 | 覆盖域名示例 |
|---|---|
| GitHub | `github.com`、`githubusercontent.com`、`githubassets.com`、`ghcr.io`、`githubcopilot.com` |
| Google | `google.com`、`googleapis.com`、`gstatic.com`、`googleusercontent.com`、`ggpht.com`、`googleapis.cn`、`gstatic.cn` |
| Hugging Face | `huggingface.co`、`huggingface.com`、`hf.co` |
| YouTube | `youtube.com`、`youtu.be`、`ytimg.com`、`googlevideo.com` |
| NPM | `npmjs.com`、`npmjs.org`、`yarnpkg.com`、`unpkg.com`、`jsdelivr.net`、`esm.sh` |
| PyPI | `pypi.org`、`pythonhosted.org`、`pypa.io` |
| Docker Hub | `docker.com`、`docker.io`、`dockerhub.com` |

默认 `cn-direct` 模式下，以下非 `.cn` 国内镜像走直连，避免消耗代理流量：

```text
registry.npmmirror.com
mirrors.aliyun.com
mirrors.cloud.tencent.com
mirrors.huaweicloud.com
hf-mirror.com
docker.m.daocloud.io
```

`.cn` 镜像/站点仍由 `DOMAIN-SUFFIX,cn,DIRECT` 覆盖。

默认还会阻断 `UDP/443`（QUIC），让浏览器/下载器回退到更稳定的 TCP HTTP/2，
可通过 `quic=0`（别名 `block_quic=0`）关闭；`services=0`（别名
`service_rules=0`）恢复 0.2.29 的纯规则集。各开关可组合：

```text
?target=singbox&quic=0          # 保留服务分流，关闭 QUIC 阻断
?target=singbox&services=0      # 保留 QUIC 阻断，关闭服务分流
?target=singbox&services=0&quic=0
```

服务端可用 `ostium service check` 或 `GET /api/v1/services` 检查服务端出口
连通性；探测失败会自动重试一次。

## 防封禁 TLS 分片

部分网络会对 TLS ClientHello 做明文特征匹配。可按需给 VLESS Reality / Trojan
出站开启 TLS 分片（默认关闭，开启后会增加握手耗时）：

```text
/sub/<token>?target=singbox&fragment=record   # 仅分片 TLS record（推荐先试）
/sub/<token>?target=singbox&fragment=full     # TCP 层 TLS 握手分片
/sub/<token>?target=clash&fragment=record     # Mihomo: fragment: true
```

别名：`tls_fragment=`；`fragment=1` / `true` 等价 `record`；`fragment=full` /
`tls` 等价 `full`；`off` / `0` 关闭。只作用于带 TLS 的 VLESS/Trojan 出站，
Shadowsocks 与 Hysteria2 不受影响。

## 客户端

| 客户端 | 使用链接 |
|---|---|
| v2rayN / v2rayNG / Shadowrocket / NekoBox | 默认 Base64 |
| Clash Verge Rev / Mihomo Party / OpenClash | `?target=clash` |
| sing-box 官方客户端 | `?target=singbox` |
| 手动导入 / 调试 | `?target=uri` |

## 响应头

```http
Subscription-Userinfo: upload=...; download=...; total=...; expire=...
Profile-Update-Interval: <settings.subscription_update_interval>
Profile-Title: <user>@<server_name> 或 base64:<...>
Cache-Control: private, no-store
Referrer-Policy: no-referrer
X-Robots-Tag: noindex, nofollow
```

缓存策略可在「设置 → 订阅缓存策略」切换：

- `no_store`（默认）：`Cache-Control: private, no-store`，不返回 ETag；
- `revalidate`：`Cache-Control: private, no-cache`，返回 `ETag`，支持
  `If-None-Match` 304（支持精确值、弱校验 `W/`、逗号列表与 `*`）。
  客户端可私有缓存，但每次必须重新验证。

`total=0` 表示不限；`expire=0` 表示不过期。非 ASCII 的
`Profile-Title` 使用客户端约定的 `base64:` 前缀，而不是百分号编码。
`upload`/`download` 来自持久化的方向计数，月度重置与手动重置会归零。

## 状态码

| 情况 | 状态 |
|---|---|
| token 不存在或格式错误 | 404 |
| 用户被禁用 / 到期 / 超配额 | 403 |
| 没有可用线路 | 403 |
| 未知 target | 400 |
| 限速 | 429 + `Retry-After` |
| 正常 | 200 |

## Token 安全

- 32 字节随机 token；数据库只存 SHA-256 哈希与 AES-GCM 加密副本。
- 控制台默认打码；显示需要 POST，并写入审计。
- 轮换后旧 URL 立即失效。
- 日志、审计、诊断包不记录完整 token。

## 订阅内容

- **Base64**：每行一条分享 URI，整体 Base64。
- **Clash**：`Ostium` 选择组、`Auto` 自动测速、私有地址直连、
  `DOMAIN-SUFFIX,cn,DIRECT`、`MATCH,Ostium`。订阅只包含 `proxies`、
  `proxy-groups`、`rules`；DNS、端口、运行模式、IPv6 由客户端管理。
- **sing-box**：完整客户端配置，mixed 入站 `127.0.0.1:7890`，不启用 TUN；
  默认不覆盖客户端 DNS。`tfo=1` 在 TCP 出站写入 `tcp_fast_open`，`mux=1`
  为 Trojan / SS2022 写入 `multiplex`（h2mux）。
- **URI**：便于复制单节点。

默认不依赖 `GEOIP` / `GEOSITE` 数据库，因此缺少 MMDB 的客户端也能加载。
生成的 Clash YAML 通过 `mihomo -t`，sing-box JSON 通过 `sing-box check`。

## 自检

控制台「订阅」页每行有「订阅自检」按钮，用户详情页的订阅面板也提供
「兼容性自检」。它会检查四种订阅结构，并在服务器安装了
`mihomo` / `sing-box` / `xray` 时额外运行配置校验。

命令行：

```bash
ostium subscription check --user alice
```

详细矩阵见 [客户端兼容性](operations/client-compatibility.md)。
