# 管理与共享部署

本页给维护 22124 共享安装的账号。普通用户只需要 `pex88 restart` 与 `pex88 url`。

## 1. 安装布局

```text
/data/tools/pex88/
├── current -> v0.9.9
├── v0.8.9/            上一版，保留用于回滚
├── v0.9.9/            当前安装
└── pex88_kb/           共享问题库
```

版本目录 `root:root`，用户只读；共享问题库对 `ai_dy` 与 `dy2025` 可写。

## 2. ACL

部署脚本从显式 `admins` 与非空 `accounts` 授权读取名单，为新版本和站点配置应用读权限，并以各用户身份检查版本和入口。共享 KB 只在 `inbox/` 授予写权限。历史版本和既有 ACL 不会自动撤销；收紧权限时需由管理员单独核查。

Web 的 Restart 与命令行 `pex88 restart` 共用运行中服务的队列守卫。任务排队、运行、取消中、收尾中或自动降阶计划运行中时拒绝重启。从旧版首次升级时，等任务结束后停止旧服务，再用 `pex88 restart` 启动新版。

## 3. 账号接入

每个账号执行一次：

```bash
bash /data/tools/pex88/current/install.sh
source ~/.bashrc
pex88 restart
pex88 url
```

端口固定：ai_dy `8901`，dy2025 `8902`。token 在 `~/.pex88/`，权限 `0600`。不要写站点级或用户级 `cdsinit`；Virtuoso 菜单由用户手工加载 `skill/pex88_menu.il`。

## 4. 升级

```bash
# 在别处构建好包，拷到 /tmp，然后以 root:
tar xzf pex88_v<ver>_<stamp>.tar.gz -C /tmp/pex88_root_<tag>
cp -a /tmp/pex88_root_<tag>/pex88_v<ver>_<stamp> /data/tools/pex88/v<ver>
chown -R root:root /data/tools/pex88/v<ver>
chmod -R u=rwX,g=rX,o= /data/tools/pex88/v<ver>
setfacl -R -m u:ai_dy:rX,u:dy2025:rX /data/tools/pex88/v<ver>
ln -sfn v<ver> /data/tools/pex88/current
su - ai_dy -c 'source ~/.bashrc; pex88 restart'
su - dy2025 -c 'source ~/.bashrc; pex88 restart'
```

部署脚本会比较包内与共享 `causes.json` 的版本，只有更高才覆盖，并先做时间戳备份。

## 5. 回滚

```bash
ln -sfn v<old> /data/tools/pex88/current
cp -a /data/tools/pex88/pex88_kb/causes.json.bak.<stamp> \
      /data/tools/pex88/pex88_kb/causes.json
```

重启两个账号。工具版本与问题库可独立回滚。

## 6. 问题库升级

1. `pex88 triage --since 30 --out <可写目录>`。
2. 读 `log_paths.run` 与 `lvs_report`，不要只看第一行。
3. 定策：新原因、收窄已有规则、或只记录。
4. 编辑包内 `kb/causes.json`；新增原因升 minor。
5. 用真实片段或合成字符串测试，确认旧样例不被抢走。
6. 把 diff 给负责人确认后再部署。
7. 部署前备份；验收 `pex88 help --list` 与 `version`。
8. 把已复核摘要从 `inbox/` 移到 `archive/`。

## 7. 健康检查

```bash
curl -sI http://127.0.0.1:8901/ | grep Server
pex88 status
pgrep -af "pex88.py serve"
```

`~/.pex88/logs/web.log` 是服务日志；任务日志在各任务目录下。

## 8. 配置与状态备份

`pex88 backup` 负责那些无法再生的少量文件。快照是写入**之前**的副本，
所以里面永远是上一版内容:

| 键 | 文件 |
|---|---|
| `config.json` | `~/.pex88/config.json` |
| `token` | `~/.pex88/token` |
| `stats/stage_times.json` | `~/.pex88/stats/stage_times.json` |
| `kb/...` | 共享问题库 |
| `site/...` | `site/access.yaml` |

通过 `atomic_write_json()` 的写入会自动留旧版本；token 写入单独调用
同一个函数。内容没变就跳过，重复保存不占空间。

```bash
pex88 backup status                      # 对象数、份数、体积、最新时间戳
pex88 backup list --key config.json      # 某个对象的全部快照
pex88 backup snapshot --all --reason manual
pex88 backup snapshot --site --reason policy-edit   # 改 access.yaml 前先跑一次
pex88 backup restore --key config.json --stamp 20261210-031000-0001
pex88 backup prune --days 360
```

存储默认 `/data/pex88_backup/<user>/objects/<key>`，不可写时回落到
`~/.pex88/backup` (`PEX88_BACKUP_ROOT` 可覆盖)。保留 360 天、每键最多 500 份。

### 健康检查

备份停摆不能悄无声息，所以每日基线会写心跳，每次失败都会留记录:

```bash
pex88 backup status     # 不新鲜或有错误时返回 1
pex88 status            # backup_ok / backup_reasons / backup_heartbeat 三个字段
```

以下任一成立即判不健康: 48 小时没有基线、24 小时内有快照失败
(`<store>/errors.log`，最多 200 行)、存储不可写。`pex88 status` 两种情况都返回 0，
只往 stderr 打 `warning: backup: ...`，免得把备份问题误判成工具坏了。

恢复前会先把当前版本留成 `before-restore`，所以恢复错了还能再回退。
任务元数据、任务目录、OA 视图与缓存不在范围内: 它们可重造，或体积太大
不适合每次写入都拷一份。

由管理员运行 `tools/install_backup_cron.sh` 为策略内账号安装每日基线；`tools/install_offsite_export.sh` 安装每周导出。全量心跳记录成功覆盖键 (包括无需重复复制的键)，`--site` 不更新全量心跳。恢复只接受注册的普通对象，先保留当前版本再原子替换。异地包只在逐账号心跳、共享备份根及包内成员核验通过后交付；需在目标主机另行验收。

## 9. 主机与工艺 profile

profile 是数据，不是代码：

```text
config/technologies/*.yaml    随包默认工艺
config/hosts/*.yaml           随包默认主机 (22124、22122、generic)
site/technologies/*.yaml      站点覆盖 (可选)
site/hosts/*.yaml             站点覆盖 (可选)
```

主机选择顺序：`PEX88_HOST` > `~/.pex88/config.json` 的 `host` > 主机名匹配 > `generic`。
查看与校验：

```bash
pex88 config paths
pex88 config show --tech t28
pex88 config check --deep
```

`--deep` 检查必需文件、工具命令与 `version_min`。任务 JSON 记录
`profile.digest`，便于复现当时的解析结果。

## 10. 站点路径

`site/site.yaml` 存放代码里不该出现的三个绝对路径:

```yaml
work_root: /data/Work_%s/PEX88    # %s 是账号名
kb_dir: /data/tools/pex88/pex88_kb
backup_root: /data/pex88_backup
```

文件或某个键缺失时, 回退到相对账号的默认值 (`~/PEX88/<账号>`, `~/.pex88/kb`,
`~/pex88_backup`); `PEX88_BACKUP_ROOT` 仍可覆盖 `backup_root`。首次部署时由
`tools/deploy.sh` 写入, 因此发布包与公开树里都不含实验室路径。

## 11. 账号可见性

`site/access.yaml` (或随包的 `config/access.yaml`) 限制账号可提交的工艺：

```yaml
default_policy: deny
admins: [ai_dy]
accounts:
  ai_dy:  [gf45, t28, t12, gf22]
  dy2025: [t28, t12]
```

最终列表为 `accounts[账号] ∩ host.enabled_technologies`；管理员可见全部。未授权
工艺不出现在 Web 表单中，`/api/run` 与 CLI 会以 403 或错误拒绝；已有 job 仍可
查看。核对：

```bash
pex88 access --account dy2025
```

