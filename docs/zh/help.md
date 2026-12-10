# 帮助

## 先看这些地方

- 任务卡 → **View details** → Steps / Setup / Outputs。
- `<task>/logs/run.log` 与各阶段 `logs/stage_*.log`。
- `<task>/lvs.report` 查看 LVS 错误。
- `pex88 triage` 与 `pex88 help <cause_id>` 查看已知故障模式。
- [任务目录与产物](outputs.md) 查看任务保留的全部文件。

## 常见问题

| 现象 | 可能原因 | 处理 |
|---|---|---|
| 浏览器显示 `unauthorized` | bootstrap cookie 缺失或过期 | 查看 `pex88 url` 输出，在浏览器提示中输入 token |
| 页面打不开 | 服务没起或端口不对 | `pex88 status`、`pex88 restart`，检查 `~/.pex88/run/web.pid` |
| Virtuoso 里没有菜单 | 没 load `pex88_menu.il` | 在 CIW 执行 `load("/opt/pex88/current/skill/pex88_menu.il")` |
| 菜单打开后 Technology 不对 | 旧菜单没有 Technology 字段 | 重新 load 菜单，或选 `auto` 让 `/api/infer-tech` 推断 |
| Open folder 报 `DISPLAY is not set` | 服务从 SSH 启动 | v0.1.30+ 会自动找本账号 VNC socket；确认 `~/.Xauthority` 存在 |
| 预检拒绝任务 | cds.lib DEFINE、cell/view 或 `data.dm` 工艺不匹配 | 按提示修库，或选正确的 Technology |
| LVS INCORRECT | 引脚、电源地或 virtual connect 不对 | 看 `lvs.report`；试 `Configure LVS → POWER_GROUND_NETS` |
| T28/T12 报 `Source could not be read` | CDL 含 `rupolym` / `cfmom_2t`，缺 `source.added` | 任务应 include `<task>/source.added`；检查 CDL 头 |
| T12 输出名带 `_CCbest` / `_CCworst` | Calibre 写了角点后缀 | PEX88 会改名为 `<cell>.<ext>`；检查任务目录 |
| SPECTRE 视图报 `SFE-868` | 缺 `.spectre.pex` 或 `.pxi` | 用 v0.2.2+ 重建视图，伴生文件会自动复制 |
| ADE 实例没有端口 (`SFE-45`) | 实例绑到了原始文件而不是视图 | 改绑 `pex88_dspf_*` 或 `pex88_spectre_*` 视图 |
| DSPF 后仿波形不对 | CDL 与 DSPF 端口顺序不同 | 用 v0.2.1+ 重建视图，DSPF 端口会按 CDL 对齐 |
| 任务一直 `queued` | worker 上限或前一个任务占着槽位 | `pex88 status`；等待或取消阻塞任务 |
| 端口被占用 | 手工启动的旧 `serve` 进程 | `pgrep -af "pex88.py serve"`，停掉后 `pex88 restart` |

## 寄生情况查看

见 [寄生查看器](parasitics.md): 总览、网络表、耦合矩阵、RC 拓扑与 CSV 导出。

## 带 RC 的原理图

见 [RC 降阶](reduction.md) 的 plan 选项、缓存与产物，以及
[后仿视图](postsim.md) 的命名、覆盖与 ADE 用法。

## 任务进度

阶段边界的百分比是真实的。LVS / PEX 长步骤内部 Calibre 不输出可用百分比,
所以进度条对已完成阶段画实色, 当前阶段叠加斜纹估算段, 文字显示
`LVS · 62% · 2m 13s elapsed (~1m left)`。估算值由日志里程碑与同类历史任务的
中位时长合成, 只能当 ETA 参考, 不是实测完成度。

## 日志与诊断

```bash
pex88 status
pex88 list
pex88 log <job_id>
pex88 triage
```

`~/.pex88/logs/web.log` 是服务日志，`~/.pex88/logs/launch.log` 是 Virtuoso
菜单启动器日志。任务目录保留该任务用到的全部文件。

## 重置或修复账号

```bash
pex88 restart
pex88 url
```

token 丢失时 `pex88 url` 会重新生成。不要随意删除 `~/.pex88`，否则会丢失表单
记忆和任务索引；`out_root` 下的任务目录不会自动删除。
