# PyPI 发布

Ostium Server 的 Python 包名沿用 0.1.x 的 **`ostium-ctl`**，命令仍是 `ostium`。

这样可以直接复用已有的 PyPI 项目和 `release.yml` trusted publisher，
不需要为 0.2.x 新建项目名。

## 0.2.32 发布记录

2026-12-20 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.32/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.32` / `:latest`
- GHCR digest：`sha256:e638c7b408843429fae20c5fb35700c9ae6346d92d4174062138ac704f1db43f`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.32
- tag：`v0.2.32`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，revision 51/51，doctor 24 PASS / 1 WARN /
  0 FAIL；服务探测 7/7 可达；订阅自检 52 域名 PASS；`fragment=record/full`
  在 sing-box / Clash 均已生效

本版为专项服务增加可选 TLS 分片（`fragment=record|full`）、扩展至 52 个
服务域名（含 Google `.cn` 服务域与 NPM CDN），worker 增加 15 分钟服务探测与
`service_unreachable` 告警。

## 0.2.31 发布记录

2026-12-20 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.31/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.31` / `:latest`
- GHCR digest：`sha256:3ea03f1d976df8decad63838f1179cae2be8f0eb3c79151e14237c26c8120ea5`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.31
- tag：`v0.2.31`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，revision 50/50，doctor 24 PASS / 1 WARN /
  0 FAIL；运行时配置 `optimistic=true`, `cache_capacity=4096`；服务探测 7/7
  可达且无 httpx INFO 噪点；订阅自检与 `Services`/QUIC 规则通过

本版为七个专项服务增加独立 `Services` 出站组与默认 QUIC 回退（`quic=0`
可关闭），服务端 DNS 增加乐观缓存与 4096 容量，服务探测失败自动重试并
静默 httpx 日志。

## 0.2.30 发布记录

2026-12-20 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.30/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.30` / `:latest`
- GHCR digest：`sha256:ecae5d513db65336bb048ade19d271b3e9fa73dfa08755408867f23ec516a0b8`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.30
- tag：`v0.2.30`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，revision 49/49，doctor 24 PASS / 1 WARN /
  0 FAIL；`ostium service check` 7/7 服务可达；订阅自检专项分流 PASS
  （7 个服务 / 44 个域名 / 6 个直连镜像）

本版为 GitHub、Google、Hugging Face、YouTube、NPM、PyPI、Docker Hub 增加
显式分流规则与国内镜像直连，订阅自检增加专项服务检查，并新增
`ostium service check` / `GET /api/v1/services` 连通性探测。

## 0.2.29 发布记录

2026-12-15 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.29/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.29` / `:latest`
- GHCR digest：`sha256:851c0524b312c348ff67eb07fd4f62ba85932c3bc9815d337ac76c48aa10ef54`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.29
- tag：`v0.2.29`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，revision 48/48，doctor 24 PASS / 1 WARN /
  0 FAIL；CLI/API 批量 dry-run 均返回 1 个匹配用户，未改动生产用户

本版增加控制台/API/CLI 用户批量操作，补齐 `quota_exceeded` 告警与配额告警
清理，并修复订阅 `If-None-Match` 弱校验/列表/`*` 处理。

## 0.2.28 发布记录

2026-12-15 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.28/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.28` / `:latest`
- GHCR digest：`sha256:9886a428c96b84a6f1632ca3e6870037e6e89eaa245074a8e4fd37bffe3840ee`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.28
- tag：`v0.2.28`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，BBR + fq + TFO=3 生效，doctor TCP acceleration
  PASS（24 PASS / 1 WARN / 0 FAIL），配置 revision 47/47；订阅 `tfo=1&mux=1`
  已生效，默认订阅保持原样

本版聚焦网络加速：安装器启用 BBR/fq/TCP Fast Open 内核调优，doctor 增加
TCP acceleration 检查；服务端新增 TCP Fast Open、嗅探超时和 Hysteria2 BBR
设置；订阅支持 `tfo=1` / `mux=1` 低延迟参数；同步升级 Django 6.1.4 与
filelock 4.6.1 修复上游安全公告。

## 0.2.27 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.27/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.27` / `:latest`
- GHCR digest：`sha256:2c78f0a285a864d64e802291b2caed65068e0af10f2bf258f6fbd177570028d8`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.27
- tag：`v0.2.27`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，备份 fixture 校验通过，preflight 23 PASS / 1 WARN / 0 FAIL；邮件告警未启用

本版增加邮件告警、测试邮件和发送审计，并让备份验证检查 database.json 是否为
合法 Django fixture。

## 0.2.26 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.26/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.26` / `:latest`
- GHCR digest：`sha256:b3f9b6b7123ac33ca46688e5c4b5ee1a0e084c26f78343586a3674ac354f1447`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.26
- tag：`v0.2.26`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，CLI/API 导入 dry-run 均显示 updated=1，
  订阅默认 `private, no-store`（revalidate 未启用）

本版增加用户导入更新模式、API 用户导入，以及可选订阅 revalidate 缓存 +
ETag/304。

## 0.2.25 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.25/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.25` / `:latest`
- GHCR digest：`sha256:a1c1fd889591613dbe4620d86d07f7480c1654e1262ec4f1cb8e4cc1afa38f90`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.25
- tag：`v0.2.25`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，stats 排序、cert status 正常，Webhook
  未配置（测试按钮会提示先保存）

本版增加 Webhook 测试与发送审计、`cert renew` 手动续期、API key 最后 IP，
并修复 stats Top 用户排序。

## 0.2.24 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.24/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.24` / `:latest`
- GHCR digest：`sha256:5e830af3874c104f204f44ec68e939e69272e90f5812b9c2d90519a384b113b4`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.24
- tag：`v0.2.24`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，API 用户导出/流量实测可用，备份复制接口
  在未配置复制命令时按预期返回 400

本版补齐控制台/API 操作：用户导入预览、备份立即复制、API 用户导出/流量、
API 备份复制；CLI 与控制台共享用户导入校验。

## 0.2.23 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.23/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.23` / `:latest`
- GHCR digest：`sha256:a85801404973c6ae90d74db4573483044450c73f20278ae56e9d58ae35d02fdc`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.23
- tag：`v0.2.23`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，`ostium stats`、用户流量导出和线路占比数据实测可用

本版补充统计闭环：仪表盘线路占比、`ostium stats`、用户流量 CSV/JSON 导出，
并让线路流量历史跟随 `traffic_retention_days` 清理。

## 0.2.22 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.22/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.22` / `:latest`
- GHCR digest：`sha256:68d578ff540df413aedb0e762654c44feb9573f5c87dff1019e53031c327076b`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.22
- tag：`v0.2.22`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，`cert status` 显示 certbot.timer active、
  Caddy 证书 76 天；doctor 的 Certbot timer PASS；复制指标修复为 0/0

本版增加证书续期状态、`certbot.timer` 检查、Caddy 入口证书告警，修复
备份复制指标语义和用户导出筛选。

## 0.2.21 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.21/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.21` / `:latest`
- GHCR digest：`sha256:95bf2e66aa03cf14f5ba0212810ec7466a51539663599549ac51318ccf577f8f`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.21
- tag：`v0.2.21`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，`proxy.0003_inboundtrafficdaily` 已应用；
  本地 VLESS 测试产生 4 条线路流量行，API 与 Prometheus 均可读

本版增加按线路每日流量统计、线路页今日/30 天流量、统计 API 和
`ostium_inbound_traffic_bytes` 指标。

## 0.2.20 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.20/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.20` / `:latest`
- GHCR digest：`sha256:4a8d6c313755297651c45c0ce58fb4fcc611116cff90b2ca629ab7122c9981b7`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.20
- tag：`v0.2.20`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，用户 JSON 导出 1 人、无 token/password/uuid，
  `user import --dry-run` 正确跳过已有用户，preflight 22 PASS / 1 WARN / 0 FAIL

本版增加管理面效率功能：控制台 API 密钥管理、用户 CSV/JSON 导入导出、
按状态批量启用/停用/重置/删除用户。

## 0.2.19 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.19/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.19` / `:latest`
- GHCR digest：`sha256:0e256cd5dec0d1c01cc3fd7f364f5f6668d8dc99b4c38d6b3d533e19133ebb36`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.19
- tag：`v0.2.19`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，`preflight` 22 PASS / 1 WARN / 0 FAIL，
  新指标和 `audit export` 实测可用

本版为 5 项核心运维迭代：备份/入口/证书/用户指标、审计 CSV/JSON 导出、
异地复制失败自动重试、用户到期提醒与筛选、升级前 `preflight`。

## 0.2.18 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.18/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.18` / `:latest`
- GHCR digest：`sha256:cb2bcf18b115db93ceaa48608389707d0d175fb6ff5fb42e446a7989d42de68b`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.18
- tag：`v0.2.18`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，`backup copy` 实测成功且 SHA256 一致；
  doctor 的 Automatic backups / Backup verification 通过，Offsite copy 按预期
  提示未配置

本版增加异地复制钩子：`OSTIUM_BACKUP_COPY_COMMAND`、`ostium backup copy`、
`backup.copied`/`backup.copy_failed` 审计、`backup_copy_failed` 告警，以及
系统页和 doctor 的异地复制状态。

## 0.2.17 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.17/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.17` / `:latest`
- GHCR digest：`sha256:73408768a135cc39e29edc2bb75955eb42d65d4ac2e0ac7fc6e979a46f437511`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.17
- tag：`v0.2.17`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，worker 已自动复验最新自动备份，
  `ostium backup verify`、doctor 的备份检查全部通过

本版增加备份可靠性：自动备份创建后立即验证、24 小时内定期复验、备份过期/
缺失/不可读告警、`ostium backup verify` CLI，以及系统页和 doctor 的验证状态。

## 0.2.16 发布记录

2026-12-02 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.16/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.16` / `:latest`
- GHCR digest：`sha256:3a421df9df44ed64671cc97b66a94d7fef11dc56c9491743fb33d229e4cac141`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.16
- tag：`v0.2.16`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，`entrypoint check` 与 doctor 的 Caddy TLS、
  Public console、入口证书检查全部 PASS

本版增加入口可达性自检：`ostium entrypoint check`、doctor 的 Caddy/公网入口检查、
系统页入口状态卡、worker `entrypoint_unhealthy` 告警，以及安装/升级后的入口检查。

## 0.2.15 发布记录

2026-11-30 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.15/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.15` / `:latest`
- GHCR digest：`sha256:fcc4be495fe91c122efaf4a0a6c9444bf8af5f4fe2a0ca1f388868d0c6bcb876`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.15
- tag：`v0.2.15`
- CI / UI / clients E2E / compose E2E：全部通过
- 服务器：149.88.67.136 已升级，health/ready 200，doctor 通过，
  `backup list`、下载、验证、`restore --dry-run` 和删除实测可用

本版补齐备份与恢复闭环：控制台下载、验证、删除和备份状态卡，CLI
`restore --dry-run`，正式恢复前自动创建 `pre-restore` 安全快照，以及完整的
备份生命周期审计。

## 0.2.14 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.14/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.14` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.14
- tag：`v0.2.14`

本版修复升级前自动备份：页面设置的备份密码文件现在也能触发 pre-upgrade
备份，不再只检查 `OSTIUM_BACKUP_PASSWORD` 环境变量。

## 0.2.13 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.13/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.13` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.13
- tag：`v0.2.13`

本版聚焦 UDP 稳定性：安装器自动调大 UDP 缓冲，doctor 增加 UDP/Hysteria2
检查，订阅新增 Stable TCP 优先组，自动备份写入审计事件。

## 0.2.12 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.12/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.12` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.12
- tag：`v0.2.12`

本版聚焦线路稳定性与防封禁：线路健康页、worker 端口异常告警、随机高位端口、
Reality 伪装轮换和线路自检 CLI。

## 0.2.11 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.11/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.11` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.11
- tag：`v0.2.11`

本版新增页面设置自动备份密码：密码写入 `secrets/backup-password`（0600），
不进入数据库和备份文件；环境变量仍优先。手动备份表单同时中文化。

## 0.2.10 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.10/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.10` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.10
- tag：`v0.2.10`

本版是客户端兼容性质量版本：真实 Mihomo / sing-box / Xray E2E、
`ProfileOptions` 策略、`ostium subscription check`、控制台订阅自检、
首次部署检查清单和客户端兼容性文档。

## 0.2.9 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.9/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.9` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.9
- tag：`v0.2.9`

本版修复 Clash / Mihomo 订阅自带 DNS 导致客户端断网的问题。订阅不再写入
`dns` 段，由 Clash Verge 等客户端保留自己的 DNS 覆写和解析设置；sing-box
订阅同样不再强制 DoH。

## 0.2.8 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.8/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.8` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.8
- tag：`v0.2.8`

本版修复订阅完整链接被裁切的问题：长 URL 自动换行、点击文本可全选、
链接框内提供“复制”按钮，并增加剪贴板失败时的兼容回退。

## 0.2.7 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.7/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.7` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.7
- tag：`v0.2.7`

本版把控制台里所有跳往 Django Admin 的入口收回 Aurora 控制台：
新增用户、用户编辑、证书管理、线路管理、审计查看都在控制台内完成。
Django Admin 仅保留为应急数据管理界面，不再出现在控制台导航中。

## 0.2.6 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.6/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.6` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.6
- tag：`v0.2.6`

本版修复证书链路：安装/升级自动导入已有 certbot 证书；线路页可直接选择；
证书导入支持上传文件、选择服务器暂存目录、粘贴 PEM。

## 0.2.5 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.5/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.5` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.5
- tag：`v0.2.5`

本版修复控制台设置字段渲染、证书导入页、系统配置状态说明、API 文档 CSP、
Django Admin 中文分组和用户配额显示。

## 0.2.4 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.4/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.4` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.4
- tag：`v0.2.4`

本版修复生产 settings 的 `SECURE_REDIRECT_EXEMPT` 去掉前导斜杠，使
`/healthz`、`/readyz`、`/metrics` 不再被 301 重定向。

## 0.2.3 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.3/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.3` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.3
- tag：`v0.2.3`

本版修复 systemd 下 `ostium web` 找不到 venv 内 gunicorn 的问题。

## 0.2.2 发布记录

2026-11-19 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.2/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.2` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.2
- tag：`v0.2.2`

本版修复：安装器默认使用 release 资产（wheel + sdist + prebuilt sing-box），
不再默认源码构建；同时移除 Chart.js source map 引用并修复生产 `collectstatic`。

## 0.2.1 发布记录

2026-11-18 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.1/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.1` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.1
- tag：`v0.2.1`

## 0.2.0 发布记录

2026-11-18 已完成全量发布：

- PyPI：https://pypi.org/project/ostium-ctl/0.2.0/
- GHCR：`ghcr.io/thzxxart/ostium-server:0.2.0` / `:latest`
- GitHub Release：https://github.com/ThzxxArt/Ostium/releases/tag/v0.2.0
- tag：`v0.2.0`

## 这个包包含什么

PyPI wheel 包含：

- Django 应用、迁移、模板、静态 CSS/JS/字体/图标；
- `ostium` 命令行入口；
- PyPI 长描述 `docs/pypi-readme.md`。

PyPI wheel **不包含**：

- systemd unit、Caddyfile、certbot hooks、Dockerfile/Compose；
- 生产数据目录、证书、备份。

所以：

- 只想在 Python 项目里使用 `ostium` 命令：可以 `pip install ostium-ctl==0.2.32`。
- 要部署完整服务端：使用 [一键在线安装](../tutorials/from-zero.md) 或源码
  `install.sh`，它会同时安装部署资产。

## 发布前检查

```bash
uv sync --frozen --extra dev
uv run pytest -q
uv run mkdocs build --strict
uv build
```

检查 wheel：

```bash
unzip -l dist/ostium_ctl-0.2.32-py3-none-any.whl | head
```

## GitHub Actions 可信发布

发布入口是 **`release.yml`**，不再使用单独的 `pypi.yml`。已有的 PyPI
trusted publisher 应保持：

```text
project:     ostium-ctl
owner:       ThzxxArt
repository:  Ostium
workflow:    release.yml
environment: pypi
```

如果 PyPI 上还没有为 `ostium-ctl` 配置这个 workflow，请在 PyPI 项目的
Publishing 设置中补上；GitHub 仓库的 `pypi` environment 已经存在。

手动运行：

```text
Actions -> release -> Run workflow
  version: 0.2.32
  publish_pypi: true
```

`publish_pypi` 默认是 **false**：默认只构建、校验并上传 GitHub Actions
artifact，不访问 PyPI。确认要发布时才显式设为 `true`；PyPI 版本不可覆盖，
所以不要把它当作普通的重跑按钮。

发布 job 会先运行
`uv run python scripts/verify-package.py dist`，确认 wheel 的发行名是
`ostium-ctl`、版本与 `VERSION` 一致，并包含模板、静态资源和迁移。

## 本地发布

```bash
uv build
UV_PUBLISH_TOKEN=... uv publish
```

不要把 token 写入仓库、脚本或 README。

## 安装验证

发布后：

```bash
python -m venv /tmp/ostium-pypi
/tmp/ostium-pypi/bin/pip install ostium-ctl==0.2.32
OSTIUM_DEBUG=1 OSTIUM_DATA_DIR=/tmp/ostium-pypi-data \
  /tmp/ostium-pypi/bin/ostium help
```

完整服务端仍建议使用一键安装器，因为 PyPI 包不包含 systemd/Caddy/Docker
部署资产。

## 与 0.1.x 的关系

- PyPI 项目名不变：`ostium-ctl`。
- 0.2.x 是服务端-only 重写，不再包含桌面客户端、TUN、SPA。
- 0.1.x 数据、配置、订阅 token 不迁移。
- 旧版本仍可通过 PyPI 历史版本或 `v0.1.12` tag 获取，但不应与新版本混用。
