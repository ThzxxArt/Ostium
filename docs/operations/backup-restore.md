# 备份与恢复

备份的目标不是“生成一个文件”，而是 **确认它在需要时真的能恢复**。0.2.15
起，控制台提供下载、验证、删除和状态卡，CLI 提供 `restore --dry-run`，正式
恢复前会自动创建安全快照。

## 内容

备份文件 `.ostb` 是加密 tar.gz，包含：

- `manifest.json`：版本、创建时间、字段密钥、数据库校验和；
- `database.json`：Django dumpdata（排除 sessions、admin log、django_q）；
- `certs/`：全部证书与私钥；
- `runtime/config.json`：当前生效配置。

格式：`OSTB1 | salt | nonce | AES-256-GCM(payload)`，密码经 scrypt 派生。
0.2.15 不改变备份文件格式。

## 创建

```bash
ostium backup create --password 'a-long-backup-password'
```

或在控制台「系统 → 创建备份」。密码至少 12 位；丢失密码无法解密。

自动备份：设置 `auto_backup_enabled=true`，并配置自动备份密码。worker 每
5 分钟检查一次，距上次自动备份超过 23 小时才创建新备份，保留
`auto_backup_keep` 份。

密码来源按优先级：

1. 环境变量 `OSTIUM_BACKUP_PASSWORD`；
2. 控制台「设置 → 自动备份密码」保存的文件
   `/var/lib/ostium/secrets/backup-password`（0600）。

页面密码不会进入数据库，也不会进入 `.ostb` 备份文件。环境变量优先级更高；
如果两者同时存在，页面会提示当前由环境变量管理。密码至少 12 位，丢失后无法
解密备份。

## 备份状态卡

「系统 → 备份状态」显示：

- 自动备份是否开启；
- 最近一次自动备份的时间、文件名；
- 下一次预计时间（按 23 小时间隔，worker 每 5 分钟检查）；
- 备份总数与总大小；
- 备份盘可用空间与总空间；
- 当前密码来源：环境变量 / 页面密码文件 / 未设置；
- 备份目录路径。

状态卡只显示来源，不回显密码。若自动备份已开启但密码未配置，会显示警告；
worker 会写入 `backup.failed` 审计并触发 `backup_failed` 告警。

## 下载

「系统 → 最近备份」每行提供下载；备份详情页也有「下载 .ostb」。

- 下载的是加密后的原始文件，不需要在页面输入备份密码；
- 只有已登录管理员可以访问；
- 记录 `backup.downloaded` 审计；
- 文件不存在返回 404，不会让页面 500。

下载后建议立即复制到另一台机器或对象存储，见下方「异地复制」。

## 验证

备份详情页可以验证任意一份备份：

1. 输入该备份的密码；留空时使用当前自动备份密码（环境变量优先，其次页面文件）；
2. 系统只解密到临时目录并检查：
   - `OSTB1` 魔数；
   - manifest 的产品与格式；
   - `database.json` 是否存在；
   - 数据库 SHA256 是否与 manifest 一致；
   - `database.json` 是否为合法 JSON 列表，并能被 Django serializer 解析为 fixture；
   - 证书文件数量；
   - 是否包含 `runtime/config.json`；
3. 验证不会修改数据库、证书或运行配置。

成功写 `backup.verified`，失败写 `backup.verify_failed`。审计只记录错误摘要，
不会包含密码。

也可以从 CLI 验证：

```bash
ostium backup verify /var/lib/ostium/backups/ostium-backup-....ostb
```

自动验证：

- worker 每次创建自动备份后立即解密校验；
- 最新自动备份超过 24 小时没有验证时，worker 会重新验证；
- 验证失败不会删除备份文件，方便排查；
- 连续失败会触发 `backup_verify_failed` 告警，最多每 24 小时重试一次，避免
  审计和日志被刷屏。

备份健康状态还会检查：

- `backup_stale`：最新自动备份超过 30 小时；
- `backup_missing`：数据库有记录但磁盘文件不存在。

系统页「备份状态」显示最近自动验证时间；`ostium doctor` 增加
`Automatic backups` 和 `Backup verification` 检查。

## 删除

备份详情页或「系统 → 最近备份」可以删除备份：

- 删除前弹出确认；
- 同时删除数据库记录与磁盘 `.ostb` 文件；
- 文件已经不存在时删除仍然成功，不会 500；
- 写 `backup.deleted` 审计。

自动备份仍受 `auto_backup_keep` 保留策略管理。手动删除自动备份不会关闭该策略，
后续自动备份仍会按保留份数清理最旧的 `auto:*` 备份。

## 恢复

**建议离线恢复**：

```bash
sudo systemctl stop ostium-web ostium-worker ostium-jobs
sudo -u ostium /opt/ostium/venv/bin/ostium backup restore \
  /var/lib/ostium/backups/ostium-backup-....ostb --password '...'
sudo systemctl start ostium-web ostium-worker ostium-jobs
```

### 先做 dry-run

在真正恢复前，先验证备份并查看元数据：

```bash
sudo -u ostium /opt/ostium/venv/bin/ostium backup restore \
  /var/lib/ostium/backups/ostium-backup-....ostb \
  --password '...' --dry-run
```

输出包括备份内版本、创建时间、证书文件数、是否包含运行配置和数据库 SHA256。
dry-run **不会**写数据库、覆盖证书、创建恢复前快照。校验失败返回非 0。

### 恢复前安全快照

正式恢复会先自动创建一份 `note=pre-restore` 的加密备份：

- 优先使用当前自动备份密码；
- 没有当前密码时使用本次 `--password`；
- 快照创建失败会直接中止恢复，当前实例保持不变；
- 快照成功后写入 `backup.created` 审计；
- 恢复完成后快照记录会重新登记，仍然可以在控制台下载和验证。

恢复流程：

1. 解密并校验 manifest/数据库 SHA256；
2. 创建 `pre-restore` 安全快照；
3. flush 当前数据库并 loaddata；
4. migrate；
5. 如果备份的字段密钥与当前 `OSTIUM_FIELD_KEY` 不同，使用备份密钥解密、
   再用当前密钥重新加密所有凭据，避免恢复后无法读取；
6. 覆盖证书与配置；
7. 递增 desired revision，worker 重新应用。

如果 loaddata 或后续步骤失败，会自动回滚到恢复前的数据库。若自动回滚也失败，
保留备份文件并按错误提示手动恢复。

恢复会替换当前数据库与证书。即使有自动快照，也建议先手动创建并异地保存一份
当前状态备份。

## 保留

- 自动备份按 `auto_backup_keep` 保留最近 N 份（默认 7），同时删除磁盘文件。
- 手动备份、升级前备份和恢复前快照不会被自动清理；需要时手动删除。
- 通过控制台删除备份会同时删除 `.ostb` 文件。

## 审计

备份生命周期会写入以下事件：

```text
backup.created
backup.downloaded
backup.verified
backup.verify_failed
backup.deleted
backup.restored
backup.copied
backup.copy_failed
backup.failed
```

「审计」页可以按 action 过滤。所有 detail 都不包含明文密码、token、UUID 或
证书私钥。

## 异地复制

同盘备份不是灾备。服务器磁盘损坏、误删整机或云厂商故障时，同目录备份会一起
丢失。至少保留一份在另一台机器或对象存储。

### 自动复制钩子

在 `/etc/ostium/ostium.env` 配置可选命令：

```bash
OSTIUM_BACKUP_COPY_COMMAND=rclone copy {file} remote:ostium-backups --immutable
```

- `{file}` 会被替换成新自动备份的 `.ostb` 路径；没有 `{file}` 时会把路径追加到
  命令末尾；
- 命令**不经过 shell**，参数用 `shlex.split` 拆分；不要把密码、token 或
  `--password` 写进命令；
- 命令超时 300 秒；只在自动备份创建且验证通过后执行；
- 成功写 `backup.copied`，失败写 `backup.copy_failed`；
- 连续失败触发 `backup_copy_failed` 告警；本地备份不会被删除；
- 复制失败后 worker 每 30 分钟自动重试，成功后自动解除告警；
- rclone/S3 凭据放在独立的 rclone 配置或系统凭据管理中，不要写入 Ostium
  设置、数据库或备份文件。

手动复制某一份备份：

```bash
sudo -u ostium /opt/ostium/venv/bin/ostium backup copy \
  /var/lib/ostium/backups/ostium-backup-....ostb
```

### 不用钩子手动复制

```bash
# 使用 rclone 的独立配置文件，权限 0600
rclone copy /var/lib/ostium/backups remote:ostium-backups \
  --include "*.ostb" --immutable
```

```bash
# 或使用对象存储 CLI，由系统凭据管理
aws s3 sync /var/lib/ostium/backups s3://example-ostium-backups/ \
  --exclude "*" --include "*.ostb"
```

建议：

- 用 systemd timer 或 cron 在自动备份后执行；
- 复制的是已加密的 `.ostb`，不要把备份密码和备份文件放在同一位置；
- 定期在另一台机器执行 `ostium backup restore --dry-run`，确认异地副本可读；
- 不要把 rclone/S3 凭据写入 Ostium 设置、数据库或备份文件。

系统页「备份状态」显示异地复制是否配置、最近一次成功/失败；`ostium doctor`
也会在未配置或最近复制失败时给出警告。

## 排障

- **验证失败：Could not decrypt**：密码错误或文件损坏。先确认密码来源，再检查
  文件大小与 SHA256。
- **验证失败：Database checksum does not match**：归档被截断或篡改，不要恢复。
- **下载 404**：数据库有记录但磁盘文件已丢失。检查备份盘挂载与
  `/var/lib/ostium/backups`。
- **自动备份一直不运行**：确认 `auto_backup_enabled`、密码来源和 worker 心跳；
  查看审计中是否有 `backup.failed`。
