# 版本说明与迁移

逐版本权威记录见源码包的 `CHANGELOG.md`。本页只列会改变使用方式的变更。

## 1. 近期行为变化

| 版本 | 变更 |
|---|---|
| v0.9.14 | GF22 能力标记 `has_level` 改为 `false` (仅支持晶体管级提取，行为不变) |
| v0.9.13 | T28 与 T12 的默认提取级别改为 `gate` (`--level transistor` 仍可用)；GF45 与 GF22 保持 `transistor`；派生 T12/T28/GF22 deck 不再 `PEX EXTRACT EXCLUDE` 电源网，网表节点名改用 `SOURCENAMES` |
| v0.9.12 | CLI 把 warning 打到 stderr 并写进任务摘要 (`warnings` / `xcell_hits` / `extraction_mode`)；`batch --wait` 汇总每个任务的状态与 warning；`reduce` 打印降阶 warning；`--strict` 把 warning 变成退出码 2 |
| v0.9.11 | Two-terminal 选中路径改为 2.5 px, 经过的每个节点画实心红点; 两端用更大的空心圈 (半径 6.3 px, 圈线 2.5 px) |
| v0.9.10 | RC topology 新增 Port names 开关: terminal 节点常显截断后的层次名并保留 `:s` / `:d` / `:b` 后缀, 悬停节点放大并高亮相邻电阻; Two-terminal 选中路径改到独立图层, 画在节点之上 |
| v0.9.9 | T12 CalibreView 含提取出的寄生 R/C；v0.9.9 之前生成的视图需要重建 |
| v0.9.8 | GitHub 图标移到顶栏最右侧 |
| v0.9.7 | T12 支持 CALIBREVIEW，使用 PDK 自带 iCellmap；顶栏增加 GitHub 仓库链接 |
| v0.9.6 | View plans 弹窗加宽到 `min(1440px, 96vw)`；表头去掉 "size" |
| v0.9.5 | View plans 在 plan 大小旁显示降阶网表大小 |
| v0.9.4 | GDS/CDL 导出在搬迁前解析 `cds.lib` 的相对 DEFINE/INCLUDE 路径 |
| v0.9.3 | 每个 victim 网的耦合伙伴 (`--kcc`) 默认 20；`moderate` 对负电阻网改用带符号 Kron 降阶，不再整网保留 |
| v0.9.1 | RC 对话框、CLI 与任务 API 新增精度预设 (`conservative` / `moderate` / `liberal`); 负电阻网默认保留，TICER 剪边默认关闭，`moderate` 为 3.18 MB，旧的体积优先网表为 0.74 MB; 详见 [RC 降阶](reduction.md) §1.1 |
| v0.8.7 | 顶栏显示 Web 服务的常驻内存 (每 5 s 刷新) 与 Restart 按钮，按钮调用 `pex88 restart`；当前版本的重启行为见 [本地 HTTP API](api.md) |
| v0.8.0 | 后端选择与 deck 模板移入工艺 profile: `backend_flavor`、`deck_family`、GF45 LVS/StarRC 的 `${...}` 模板与 schema 校验 |
| v0.7.15 | RC topology 默认显示版图背景 |
| v0.7.14 | RC results 的 Coupling C 不再被截断；Top nets 增加 Ground C 排序，条形宽度保留一位小数 |
| v0.7.13 | plan 记录版本、DSPF 哈希、角点/温度、部分计划网数、耗时与并行/耦合统计；TICER 误差标为未测量；View plans 增加版本/角点列与 Details 弹窗 |
| v0.7.12 | TICER 输入上限提到 100,000 节点；超过 10,000 节点的网先折并 2 度串联节点，VSS 这类大电源地网不再被跳过 |
| v0.7.11 | View plans 的 Apply 与 Delete 合并到右侧动作列；成功任务在自动清理 svdb 前记录文件数与体积并在 View details 显示 |
| v0.7.10 | RC 弹窗改选项后重新启用 Generate plan；任务列表改为精简载荷；View details 的阶段时间、CPU 与失败摘要改为异步加载 |
| v0.7.9 | TICER 消元顺序改用惰性堆：10k 节点的大网从 56 s 降到 0.2 s，降阶结果一致 |
| v0.7.8 | View details 的日志解析改为单遍并缓存，重复打开几乎即时；计划 Auto 不再按系统负载减半 |
| v0.7.7 | 计划生成改为进程池 (Web `Processes`、CLI `--processes`)；任务列表默认只渲染最近 40 条并可展开，空闲时降低轮询频率；View details 的体积统计改为异步并缓存 |
| v0.7.6 | GF22/GF45 写到任务根目录的网表会移入 `out/`，v2 任务不再报 "netlist was not produced" |
| v0.7.5 | Configure LVS 新增 LVS FILTER 输入框，Web 任务可过滤 CDL 里没有的版图器件 (GF22 bgr 示例需要 `egncap OPEN`) |
| v0.7.4 | GDS + CDL 文件模式在电源网为空时改为弹窗确认自动检测，与库模式一致 |
| v0.7.3 | 修复 GF45 任务误入 Calibre 后端；GDS / CDL / Output root 增加 Browse 按钮 |
| v0.7.2 | 按账号限制工艺可见性 (`access.yaml`)；`pex88 config check` 校验 profile、工具与版本 |
| v0.7.1 | pexhost/buildhost 主机 profile；工具路径、环境与可选 shell hook 由主机配置提供 |
| v0.6.43 | View details 把已删除的 svdb 行标注为 `auto-deleted` |
| v0.6.42 | Netlist size 在计划预览时就显示降阶 DSPF 大小；View plans 把已生成过视图的 plan 标为绿色 `done` |
| v0.6.41 | KCC 不变只换 Algorithm 或 Ground net 也会重算计划，手动计划都会写入缓存并在 View plans 中列出 |
| v0.6.40 | RC 对话框的默认视图名跟随 KCC / Algorithm / Ground net，手动编辑后锁定 |
| v0.6.39 | v0.6.38 之前的旧记录把 StarRC `.spf` 当作 `outputs.netlist` 暴露，旧任务的 RC 按钮同样恢复 |
| v0.6.38 | GF45 任务补齐 `outputs.netlist`，RC 按钮与自动 plan 恢复；查看器读取 `out/`；自动 plan 最多重试 3 次后报失败 |
| v0.6.37 | 失败任务进度条停止斜纹动画；GF45 StarRC 恢复找到 query 产物；失败诊断全英文 |
| v0.6.36 | 全工艺统一任务目录 (GF45/GF22 也进 v2)；Create post-view 跟随 `out/`；View plans 去掉 Source 列；工艺能力改为配置字段 |
| v0.6.35 | 文档与打包: 文档地图可点击、左侧按使用路径、Quick Start 补 RC 一节、新增 `tools/package.sh` |
| v0.6.34 | 仅发版工具链: 打包前检查 docs 新鲜度；运行时不变化 |
| v0.6.33 | Outputs 标题显示 `Outputs (N files · X MB)`；共享问题库 3.1.0 新增 `calibre_rule_compile` |
| v0.6.32 | T28/T12 任务目录 v2；成功任务删除 svdb、gzip 日志、删除空 `sim/`；329 个历史规则副本换软链 |
| v0.6.31 | 删除 plan 缓存时同时弹出内存 done 任务，重建才会写新缓存 |
| v0.6.30 | Netlist size KPI；View plans 小窗；plan 缓存记录 created/elapsed |
| v0.6.29 | DSPF 任务后自动生成默认 schrc plan；CLI `--auto-schrc-plan` |
| v0.6.26 | 新 schrc 视图命名与逐字段覆盖对比 |
| v0.6.25 | T28/T12 rules 改为链接暂存，不再复制 |

## 2. 迁移注意

### 任务目录 v2 (v0.6.32；v0.6.36 起全工艺)

新任务使用：

```text
in/ pdk/ decks/ lvs/ out/ reduction/ logs/
```

旧任务保持扁平布局；PEX88 两套都识别。v0.6.36 起 GF45 与 GF22 也改用这套布局。若脚本假设 `<task>/lvs.report` 或 `<task>/<cell>.dspf`，应先尝试 `<task>/lvs/lvs.report` 与 `<task>/out/<cell>.dspf`，或读任务记录的 `outputs.netlist`。

### GF45/GF22 统一布局 (v0.6.36)

GF45 的 StarRC 产物改放 `out/` (`<cell>.spf`、`.cc`、`.star_sum`、`.spice`、`postsim.scs`)，LVS 报告、summary 与 `query_output_StarRC/` 放 `lvs/`，生成的命令文件放 `decks/`。历史任务目录不搬迁，PEX88 两套都读。

### Create post-view 修复 (v0.6.36)

视图创建过去只找 `<task>/<cell>.dspf`，v2 任务因此报 `No DSPF netlist found`。现在依次读 `outputs.netlist` 与 `<task>/out/`。升级后直接重试，不需要重跑提取。

### svdb 删除 (v0.6.32)

成功任务不再保留 `lvs/svdb`。需要 Calibre RVE 排错时用失败任务，或重跑该任务。View details 显示 `auto-deleted`。

### 日志 gzip (v0.6.32)

成功后 `logs/run.log` 变为 `run.log.gz`。`pex88 log`、View details 与失败解析会自动读取；外部脚本需处理 `.gz` 文件名。

### 问题库 3.1.0 (v0.6.33)

`calibre_rule_compile` 覆盖 Calibre 规则编译失败与 INCLUDE 缺失。历史摘要保留旧分类。

### 问题库 3.2.0 (v0.8.6)

2026-12-10 的 triage 新增四条，`power_ground_missing` 同时匹配 CDL 检查输出的
`POWER_NETS not found ...`：

- `starrc_command_failed`: StarXtract 退出码非零。
- `netlist_not_written`: 提取完成但没有生成 DSPF。
- `lvs_failed_generic`: LVS 失败但报告里没有点名的规则错误。
- `profile_deck_missing`: 工艺 profile 缺少对应 deck。

历史摘要保持原有归类；新条目只对升级后完成的任务生效。

## 3. 查看运行版本

```bash
pex88 --version
curl -sI http://127.0.0.1:8901/ | grep Server
```

Web 页脚与 `pex88 status` 显示同一版本。
