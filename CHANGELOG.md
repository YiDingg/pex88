# v0.9.14 — 2026.12.20

GF22 capability flag has_level set to false (transistor-only; default_level stays transistor)

# v0.9.13 — 2026.12.19

T28/T12 default level gate; derived T12/T28/GF22 decks comment out PEX EXTRACT EXCLUDE (power nets extracted) and use SOURCENAMES.

# v0.9.12 — 2026.12.17

CLI warnings: print to stderr and the job summary (warnings/xcell_hits/extraction_mode); xcell preflight at submit; gate/TRANSISTOR mismatch recorded; empty POWER_NETS warned; batch --wait summary; reduce warnings; --strict exits 2.

# v0.9.11 — 2026.12.14

RC topology: selected two-terminal path drawn at 2.5 px with a solid dot on every node it crosses; endpoints use a larger hollow ring (r 6.3 px, 2.5 px stroke).

# v0.9.10 — 2026.12.14

RC topology: add a Port names toggle (terminal labels keep the :s/:d/:b suffix, hover enlarges the node and highlights its resistors); draw the selected two-terminal path in its own layer above the nodes at 1.8 px.

# v0.9.9 — 2026-12-13

- T12 CALIBREVIEW 现在包含寄生 R/C: `pex88/cellmap.py` 把 iCellmap 的
  `c` / `r` / `l` 三项改写成 Calibre 的寄生映射形式
  `((p cap c) (analogLib cap symbol) ((PLUS) (MINUS)))`; 此前写成
  `(c (analogLib cap symbol) ((plus PLUS) (minus MINUS)))`, `fdiBA`
  只当普通器件, 逐条报 FDI3032 并丢弃全部寄生 (T12 视图只剩器件)。
- 实测 `tutorial_design_inv_small`: FDI3032 从 20 条降为 0, FDI3014 从 7 条
  降为 0, 0 ERROR; 视图目录 36 KB → 92 KB, 日志出现
  "Placing parasitic instances"。

# v0.9.8 — 2026-12-13

- 顶栏 GitHub 图标移到最右侧 (server pill 之后), 作为最靠右的图标。

# v0.9.7 — 2026-12-13

- T12 支持 CALIBREVIEW: 使用 PDK 自带完整 iCellmap
  `09_pdk_fullcustom/N12FFC/PDK/iDeck/RCX/icellmap.yaml` (166 个模型),
  新增 `pex88/cellmap.py` 在视图生成的暂存目录把它转成 Calibre cellmap
  格式, 再由 `fdiBA` 写真实 OA 视图; 提取与 Create post-view 均可选 CALIBREVIEW。
  此前误判 "T12 无 cellmap", 根因是全树查找用了 `find ... | head -10`,
  前 10 条全是 DeviceArrayAPI 的 cellMapping 示例, 真正的 cellmap 被截断。
- `fdiBA` 的暂存目录补写一份绝对化的 `cds.lib` 副本, 修复视图生成时报
  `The library ... can not be found` 的问题。
- 顶栏新增 GitHub 图标, 点击打开 `https://github.com/YiDingg/pex88`。

# v0.9.6 — 2026-12-12

- View plans 弹窗加宽到 `min(1440px, 96vw)` (原 1080 px), 10 列表格更少折行。
- 列表表头去掉 "size": `Plan size` → `Plan`, `Netlist size` → `Netlist`; 数值格式不变。

# v0.9.5 — 2026-12-12

- schrc View plans 增加 `Netlist size` 列: 显示该 plan 写出的降阶 DSPF 字节数,
  与 plan 缓存大小 (`Plan size`) 并列; 计划生成时把大小写入缓存, 旧缓存显示 —。

# v0.9.4 — 2026-12-12

- GDS/CDL 导出改为在运行目录写一份已解析的 `cds.lib` 副本: 所有 `DEFINE` 与
  `INCLUDE` 目标按其声明文件所在目录绝对化, INCLUDE 递归展开; 用户 cds.lib 里的
  相对路径在搬迁后不再导致 strmout/si 失败。

# v0.9.2 — 2026-12-12

- The Web UI admits the account's own browser without a token: the server
  reads the client socket's uid from /proc/net/tcp{,6} and accepts callers
  whose uid matches its own. A browser on the account's desktop, or a
  connection through that account's SSH tunnel, lands straight in the UI;
  another account opening the same port gets 401. Cross-site `Origin` is
  rejected, and `peer_auth: false` in config.json restores token-only login.
- `pex88 url` reports the sign-in mode; the token prompt stays as a fallback
  for local proxies and containers that cannot present the socket.
- `tools/open-account.sh` verifies a new account with an `X-PEX88-Token`
  header from a 0600 curl config file instead of `?token=`, which v0.9.1
  refuses, so the backup cron and the first snapshot are no longer skipped.

# v0.9.1 — 2026-12-11

- RC reduction gains a precision preset: `conservative` (5 % gate, most
  accurate), `moderate` (default, 25 %) and `liberal` (50 %, negative
  resistors dropped, TICER degree-6 pruning). Pick it in the RC dialog, the
  CLI (`--precision`) or the job API; an explicit `--max-r-error` still wins.
- Multi-process plans forward the preset to the worker child; before this
  every plan with more than one worker ignored the negative-R and TICER
  switches, so `liberal` matched `moderate` on GF22.
- Negative-resistance nets are kept and skipped by default, and TICER no
  longer prunes edges, so reduced netlists stay AC-safe. GF22 bgr.dspf:
  3.18 MB / 5.4 % AC error at the two accurate presets versus 0.74 MB /
  16.4 % before.
- View names label the extraction level for every technology; the GF45
  README example uses the actual `pex88_dspf_tran_nominal_p27C` view.
- T28 gate-level extraction is corrected and an xcell-device warning covers
  T12 and blocks transistor-level jobs; the extraction mode is recorded.
- Carries the v0.9.0 lifecycle, temperature, capacitance-guard and
  automatic-plan locking fixes.

# v0.9.0 — 2026-12-11

- Harden restart, cancellation, view replacement and automatic plan locking.
- Honor explicit zero temperature and the observed T12 cworst DSPF suffix.
- Validate per-net capacitance and preserve partial-plan boundary coupling.
- Internal canary only: RC reduction has unresolved electrical equivalence findings.

# CHANGELOG

## v0.9.3 (2026-12-12)

Signed TICER and coupling accounting for the reduced RC netlist:

- Nets that Calibre extracted with negative resistors are reduced by Kron
  elimination with signed conductances instead of being kept whole.  The
  terminal DC matrix is preserved, near-cancelling stars are left as anchors,
  and negative elements that survive elimination stay in the DSPF.
- The default coupling partners per victim rises from 3 to 20.  Dropping to
  three weak partners is what dominated the AC error: GF22 bgr.dspf goes from
  16.4 % (3 partners) to 4.7 % (20 partners) for about 60 kB.
- `moderate` now uses signed TICER with degree-6 pruning.  GF22 bgr.dspf:
  3.18 MB / 5.4 % before, 0.80 MB / 4.7 % after (75 % smaller).  T28, T12 and
  GF45 stay below 0.4 % AC error on their reference netlists.
- `conservative` keeps negative-R nets unreduced; `liberal` keeps the
  drop-and-warn behaviour and lands on nearly the same netlist as `moderate`.

## v0.8.9 (2026-12-10)

修复新账号开通脚本的版本目录解析:

- 修复共享根目录拼接裸版本号的问题。先解析 `current` 实际 release，校验路径位于共享安装根内、目录名和 `VERSION` 一致且 `install.sh` 存在，再备份和修改访问策略；ACL 使用已验证的 release 路径。

## v0.8.8 (2026-12-10)

路径配置化与运维工具:

- `site/site.yaml` 接管三个绝对路径: `work_root` (`%s` 为账号名)、`kb_dir`、
  `backup_root`。`config.py` 与 `backup.py` 只保留相对账号的默认值, 首次部署由
  `tools/deploy.sh` 写该文件; 发布包与公开树里不再出现 `/data` 路径。
- `tools/package.sh` 与 `tools/prepackage_check.sh` 拒绝从脱敏公开树打包
  (`.SANITIZED` 标记或 `config.py` 里的占位路径), `make_public.py` 生成时写标记。
- 新增 `tools/open-account.sh <账号> <工艺>`: 改 `site/access.yaml`、加 ACL、
  跑 `install.sh`、修 `out_root`、重启并自检。
- `prepackage_check.sh` 增加 bump_version.sh 内嵌 Python 的编译检查。
- README 的 GF45 工艺名加反引号, 与同表其它工艺一致。

## v0.8.7 (2026-12-10)

顶栏运维入口与发版整理:

- 顶栏新增内存占用 pill，每 5 s 刷新一次服务进程的 RSS (`GET /api/memory`)，
  超过 800 MB 转黄、1600 MB 转红，悬停显示 pid 与运行/排队任务数。
- 顶栏新增 Restart 按钮 (Docs 左侧): 确认后 `POST /api/restart` 调
  `pex88 restart` 重启本账号 Web 服务；有任务在跑或排队时提示数量，
  提参子进程不是 Web 进程的子进程，重启不影响它们继续跑完；页面在服务
  恢复后自动刷新，30 s 未恢复给出提示。
- 带上 v0.8.6 标签之后的改动: `pex88 compare` 列出全部未匹配网、
  `tools/shoot_ui.py` (截图并按替换表脱敏)、`tools/deploy.sh` 清理历史
  `deploy_root_*.sh`。
- 修 `tools/bump_version.sh`: `newline="
"` 的转义此前被写成真实换行，
  脚本一执行就语法错误。

## v0.8.6 (2026-12-10)

展示口径与文档:

- GF45 的显示名统一为 `GF45 (45spclo)`: profile 的 `label`/`detail`、README、
  docs 四页、两张图、代码 docstring 与测试期望值；PDK 路径与目录名保持
  `45SPCLO` 不变。
- README 视图名口径改为 `[_<temp>C]`，注明 `<temp>` 是 `p27` / `n27` 整段。
- 架构图: 三条客户端箭头改到服务分组上边界；删掉零长度箭头与压字标签，
  配置框补 `overrides` 连线，输出箭头从分组边界起画。
- 新增三张图: RC 降阶管线、Job details 弹窗、成功后的 RC 计划页。
- `pex88/__init__.py` 的说明改为四工艺。
- TICER: 加填充预算 (边数超过源边数 2 倍即停)，修掉端子数大于 max_nodes 时
  无界 Y-Δ 造成的地网爆炸 (8 bit 计数器 VSS 由 31 816 条 R 降到 17 668 条)；
  路径电阻改为在降阶图上做两轮 Dijkstra，不再取单条最大电阻 (VSS 由
  125 MΩ 回到 7.7 kΩ)。
- 计划页去掉 "Max RC (source → reduced)" 卡片 (两个最大值取自不同网，易误读)。

## v0.8.5 (2026-12-10)

阶段 D 开源准备:

- 新增 `LICENSE` (Apache-2.0)、`CONTRIBUTING.md`、`.gitignore`。
- README 重写: 去掉顶部停留在 v0.6.31 的变更摘要，改为能力概览、亮点、
  快速开始、依赖与文档入口，末尾接 License 与 Contributing。
- 新增 `tools/make_public.py`: 从工作树生成脱敏公开树并自检，规则包括
  内部路径 (`/opt/pex88` → `/opt/pex88`、`/work/*` → `/work/*`)、
  账号 (`user1`/`user2`)、主机 (`pexhost`/`buildhost`)、实验室库与单元名；
  同时剔除 98 个历史部署脚本与 site 目录，公开树重建 `docs.json`。
- 公开树单测 325 项通过 (2 项按平台跳过)，与内部树一致。

## v0.8.4 (2026-12-10)

网表等价比较:

- 新增 `pex88/netcompare.py` 与 `pex88 compare A B`：按节点名重命名无关的
  结构指纹 (Weisfeiler-Lehman 邻域哈希，以器件引脚/端口/对地电容为锚)
  判断两份 DSPF/SPF 是否等价；元件数值按多重集另比一次。
- 支持 Calibre 小写后缀与 StarRC 大写后缀 (`f`/`pF`/`kOhm`)。
- `--map` 输出节点重命名表；`--digits` 调数值分桶精度；退出码 0/1/2。
- 真实数据验证: T28、T12、GF45 的 v0.8.0 与 v0.8.3 产物判为等价
  (T12 两次运行字节差 156 行，结构完全一致)。
- 新增 11 项测试；单测 327 项 (325 通过, 2 项按平台跳过)。

## v0.8.3 (2026-12-10)

删除 GF45 旧平铺键的一次性迁移:

- 移除 `profile.migrate_legacy_config()` 与 `config._rewrite_migrated()`；
  加载配置不再改写用户文件、不再生成 `config.json.bak.<时间>`。
- 新增 `profile.legacy_flat_keys()`：配置里若仍有 `pdk_home`、`lvs_deck`、
  `techdir_lvs` 等旧键，记一条 warning 并从内存配置中剔除；GF45 路径唯一
  来源改为工艺 profile。
- `apply_gf45_projection()` 保留：老的调用点仍从扁平键读值，但值只来自
  profile，不再来自用户配置。
- 文档 (中英) 同步改写；测试改为验证"忽略且不改写"。
- 单测 316 项 (314 通过, 2 项按平台跳过)。

## v0.8.2 (2026-12-10)

备份静默失败告警:

- `backup.snapshot()` 内部捕获异常并写入 `<store>/errors.log` (最多 200 行)，
  钩子不再依赖调用方吞异常；单次失败不会中断配置保存。
- `backup.snapshot_all()` 结束时写 `heartbeat.json`，记录时间、写入数与覆盖键，
  使"每日基线没跑"可被检测。
- 新增 `backup.health()`: 心跳缺失或超过 48 h、24 h 内出现快照错误、
  存储不可写，三者任一成立即判不健康。
- `pex88 backup status` 打印 `health` 行，不健康时逐条列出原因并返回 1。
- `pex88 status` 增加 `backup_ok` / `backup_reasons` / `backup_heartbeat` 字段，
  不健康时向 stderr 打 `warning: backup: ...`，退出码仍为 0。
- 新增 6 项测试；单测 315 项 (313 通过, 2 项按平台跳过)。

## v0.8.1 (2026-12-10)

配置与状态文件的写前快照 (备份第一阶段):

- 新增 `pex88/backup.py`: 覆盖 `~/.pex88/config.json`、`token`、
  `stats/stage_times.json`、共享问题库与 `site/` 策略目录；每次写入前
  先拷贝旧版本，内容未变则跳过。任务元数据、任务目录、OA 视图与缓存
  不在范围内。
- `util.atomic_write_json()` 统一加钩子，配置保存、KB 写入与统计落盘
  都自动留旧版本；token 与旧键迁移的独立写入点单独加钩子。
- 新增 `pex88 backup status|list|snapshot|restore|prune`，`restore`
  覆盖前会先给当前版本留一份，恢复本身可回退。
- 快照存到 `$PEX88_BACKUP_ROOT/<user>/objects/<key>` (默认
  `/opt/pex88_backup`)，不可写时回落到 `~/.pex88/backup`；默认保留
  360 天、每键最多 500 份。
- 新增 20 项测试；单测 309 项 (307 通过, 2 项按平台跳过)。

## v0.8.0 (2026-12-10)

阶段 C1/C2/C3 完成:

- C1: 四个工艺 profile 增加 `backend_flavor` 与 `deck_family`；
  `calibre.run()` 不再比较 `tech_id`，GF22 与 TSMC 分支、T28/T12 的
  `-xrc`/`-xact` 与 DFM/规则处理都从 profile 读取。
- C2: 新增 `pex88/decks.py` 最小占位符渲染器；GF45 的 LVS TVF 与
  StarRC deck 外置到 `config/technologies/gf45/decks/*.tmpl`，
  `profile.deck_path()` 解析相对模板路径，内置字符串保留为回退。
  顺带修复 StarRC 自定义模板替换在 Windows 路径含反斜杠时被当成
  正则转义的问题。
- C3: `profile._validate_tech()` 校验 `backend_flavor`、`deck_family`
  与 `decks` 类型；工艺文档补充字段说明与旧 GF45 平铺键迁移口径。
- 新增 8 项测试；单测 289 项。

## v0.7.15 (2026-12-10)

- RC results 的 RC topology 面板默认打开 Layout 背景；GDS 缺失时仍由
  image error 回退为纯 RC 拓扑，按钮取消高亮。
- 新增 1 项 UI 静态测试；单测 281 项。

## v0.7.14 (2026-12-10)

- RC results 的 Coupling C KPI 不再截断: 大字显示耦合百分比，
  副行显示 `coupling fF · ground fF`。
- Top nets 新增 `Ground C` 切换项 (c_ground)，后端 summary 增加
  `top.ground`；旧缓存无该项时由 `public_summary` 现场补算，不重解析。
- Top nets 条形宽度保留一位小数 (95.0% 而非取整 95%)，Total C 与
  Coupling C 接近时也能看出差异。
- KPI 数值字号改为 `clamp(18px, 1.3vw, 24px)`，窄窗口下
  `11730 R / 14608 C` 也不再被省略号截断。
- 新增 2 项测试；单测 280 项。

## v0.7.13 (2026-12-10)

- plan 元数据补齐: 主体写 `plan_version`、`pex88_version`、`created`、
  `elapsed_sec`、结构化 `source_info` (path/mtime/size/sha256)、
  `context` (technology/corner/temp/format/level/cell/task_dir)。
- 部分计划口径修正: `options.nets` 记录请求的网，totals 增加
  `nets_in_source/nets_requested/nets_processed`，View plans 的 Nets 列
  改用 reduced/processed，悬停显示源 DSPF 总网数。
- 新增 `timing` (parse/reduce/coupling/total)、`execution` (workers/
  parallel/fallback)、`coupling` (applied KCC、覆盖率 min/median/max、
  applied pairs) 与 `preprocess` (input/merged/output nodes)。
- TICER 的 `r_error` 标为 `r_error_kind=claimed`，界面与 CSV 显示
  `—` / `n/a`，不再把声明值当成实测 0%；totals 增加
  `max_r_error_measured` 与 `max_r_error_kind`。
- View plans 增加 Version、Corner/Temp 列与 Details 弹窗；新增
  `GET /api/reduction/<id>/plans/<file>`。
- 新增 6 项测试；单测 278 项。

## v0.7.12 (2026-12-10)

- TICER 输入上限 12,000 → 100,000。v0.7.9 的惰性堆已去掉旧实现的
  O(n²) 循环，上限不再需要压得这么低；VSS 27,961 节点实测 0.69 s。
- 节点数 > 10,000 的网先做串联预化简: 2 度非端子节点折成一条边，
  电阻串联相加、节点电容按电导分给两侧 (保留一阶矩)，并联边照常合并。
  VSS 可先去掉 14,155 个 2 度节点。
- TICER 结果 warnings 记录 `series pre-merge: N nodes folded`。
- 新增 2 项测试；单测 272 项 (270 通过, 2 项按平台跳过)。

## v0.7.11 (2026-12-10)

- View plans 表格去掉首列 Apply，动作统一放到最后一列右对齐 (Apply 在前、
  Delete 在后)，空表头不再占两列。
- 成功任务的 Calibre svdb 行在删除前统计文件数与体积，View details 显示
  `N files · X MB · auto-deleted`；升级前的老任务没有统计，显示
  `— files · — · auto-deleted`。
- 新增 2 项测试；单测 272 项 (270 通过, 2 项按平台跳过)。

## v0.7.10 (2026-12-10)

- 修复 RC 弹窗改 setup 后 `Generate plan` 永久置灰: `markPlanStale()` 停掉轮询
  时只禁用了生成按钮，没有重新启用计划按钮，旧计划跑完也没有回调，只能刷新
  页面。现在改选项即恢复按钮。
- `/api/jobs` 列表改为精简视图: 不再下发 `log_tail`、`diagnosis`、
  `cdl_subckt`、`pins` 等只在详情/单任务接口使用的字段，131 个任务的返回体
  从约 559 KB 降到约 200 KB；`/api/jobs/<id>` 仍是完整记录。
- View details 的阶段时间与 CPU 统计改为异步: 详情先返回 Job/Setup/Outputs/
  Steps，前端再请求 `/api/jobs/<id>/steps` 填入时间、CPU 与失败日志摘要；
  bgr 首次打开从 2.9 s 降到约 0.1 s 出内容。
- 失败日志摘要按日志签名缓存 (`~/.pex88/cache/details/`)，重复打开不再重读
  日志。
- 新增 3 项测试；单测 269 项。

## v0.7.9 (2026-12-10)

- TICER 消元顺序改为惰性最小堆 + 增量更新: 每次只重算被消节点的邻居，
  同分按节点名固定顺序。VBP (10,205 节点) 从 55.96 s 降到 0.19 s (约 295×)，
  降阶节点数 (290)、R 边数 (291)、total_c 与 c_ground 与旧实现一致。
- bgr 整体计划 (8 进程) 从 60.6 s 降到 2.2 s。
- 新增 `tests/test_ticer_heap.py` (3 项)；单测 266 项。

## v0.7.8 (2026-12-10)

- View details 的日志解析改为单遍扫描 (`_STAT_LINE` 合并 PROCCESSOR / cores /
  CPU TIME 三个模式)，解析结果连同阶段起始时间按日志签名缓存到内存与
  `~/.pex88/cache/details/`；3.6 MB gz 的 bgr 任务首次约 0.8 s，重复打开约
  0.05 s (原每次约 2.5 s)。
- RC 计划 Auto 去掉负载感知，固定为 `min(8, 核数, max(2, 网数//8), 网数)`；
  上限仍由 `plan_processes` 控制，显式 `--processes` 只受核数与网数限制。
- 单测 263 项 (2 项按平台跳过)。

## v0.7.7 (2026-12-10)

- RC 计划并发生成: 按网降阶放到一个干净子进程里用 fork 进程池执行，结果回传
  后仍在父进程组装计划与耦合选择，缓存与产物不变；子进程失败时自动回退串行
  并写入警告。
- Web 的 RC 弹窗新增 `Processes` (Auto/1/2/4/8/16)，CLI 的 reduce / rc-view /
  rc-view-batch / schematic / schematic-batch 新增 `--processes` (0 = 自动)。
  Auto = min(8, 核数, max(2, 网数//8), 网数)，1 分钟负载超过核数 0.6 倍时减半；
  上限可用 `~/.pex88/config.json` 的 `plan_processes` 调整。bgr 实测 124.4 s →
  56.4 s (8 进程 2.20×，16 进程无额外收益，受最慢单网限制)。
- 任务列表默认只渲染最近 40 条，底部 `Show all N jobs` 可展开；Elapsed 只更新
  运行中的任务；进度更新改用 id→job 映射；轮询在空闲时从 2 s 降到 5 s。
- View details 先立即打开，体积统计改走 `/api/jobs/<id>/totals`，完成的任务按
  目录 mtime + finished 缓存到 `~/.pex88/cache/totals/`，重复打开秒开。
- 修正 LVS FILTER 的说明口径: `egncap` 缺失是 GF22 自带示例 cell `bgr` 的
  自身缺口，不是 GF22 的普遍要求；配置框提示改为"仅当版图含 CDL 没有的器件
  时需要，例如 GF22 bgr 示例为 egncap OPEN"。
- 新增 `tests/test_reduction_parallel.py` 与 `tests/test_details_totals.py`；
  单测 262 项 (2 项按平台跳过)。

## v0.7.6 (2026-12-10)

- 修复 GF22/GF45 的 v2 任务找不到网表: 这类 deck 用相对文件名写 DSPF/SPF，
  Calibre 产物落在任务根目录，而 `_resolve_output` 只在 `out/` 里找，任务被
  误判 `Extraction finished but <cell>.dspf was not produced`。现在根目录
  的产物会被改名移动到 `out/`，再按 `outputs.netlist` 记录。
- 新增一条 `_resolve_output` 单测；单测 251 项。

## v0.7.5 (2026-12-09)

- Configure LVS 新增 `LVS FILTER` 输入框 (逗号分隔，每项须为 `<device> OPEN`)：
  保存到 `lvs_last.<工艺>`，随任务提交进 `lvs_filter`，deck 里写成
  `LVS FILTER <entry>`；与 CLI 的 `--lvs-filter` 对齐。
- 修复 GF22 版图含 `egncap` 去耦电容、CDL 无对应器件时 LVS 报
  `Different numbers of instances` 且 Web 无法补 filter 的问题。
- 新增 `tests/test_lvs_filter.py` (6 项)；单测 250 项。

## v0.7.4 (2026-12-09)

- GDS + CDL 文件模式下 `POWER_GROUND_NETS` 为空时改为与库模式一致的显式弹窗:
  先确认从所选 CDL 自动检测，再在可编辑弹窗里核对或修改网名，确认后直接提交；
  不再只在按钮下提示并等待第二次点击。
- 检测失败、取消或把列表清空时回到表单并聚焦电源网输入框，不提交任务。
- 库模式的空列表也按同样方式拦下。

## v0.7.3 (2026-12-09)

- 修复 GF45 任务在 prepare 阶段报 `KeyError: 'deck'`: `core.run_job()` 仍按
  `backend == "gf45"` 分派，而 v0.7.0 起 YAML 中 GF45 的后端名是 `starrc`，
  因此误入 Calibre 分支并读 `settings["deck"]`。现按 `starrc` / `gf45`
  分派，并补两条 dispatch 单测。
- GDS path / CDL path / Output root 三个字段增加 Browse 按钮 (原仅 cds.lib)；
  Output root 以文件夹方式选择，标题与按钮文案随目标切换。
- 单测 244 项 (1 项 Windows 符号链接权限跳过)。

## v0.7.2 (2026-12-09)

- 账号级工艺可见性: 新增 `config/access.yaml` (站点 `site/access.yaml` 可覆盖)，
  默认拒绝，支持 `admins` 名单；`allowed = accounts[账号] ∩ host.enabled`。
- Web 工艺下拉只列允许项；`/api/run` 与 CLI `run`/`batch` 对未授权工艺返回
  403 或错误；已有 job 仍可查看。新增 `pex88 access` 命令。
- 修复 buildhost 草稿主机: 无 GF45 pdk 根时投影不再报错；工艺目录与
  `config check` 默认按主机 `enabled_technologies` 过滤。
- 文档新增主机/工艺 profile 与账号策略说明；单测 242 项。

## v0.7.1 (2026-12-09)

- 主机层: 新增 pexhost/buildhost/generic 三份 host profile，声明 PDK 根、工具路径与
  版本、环境变量、shell hook 与输出根；工具解析改走 host profile。
- 新增 `pex88 config check|paths|show`；`--deep` 检查 required 文件、命令与
  工具版本，错误给出文件与主机来源。
- 子进程环境统一由 `profile.environment()` 组装 (inherit_env + host env +
  可选 hook)，GF45 与 Calibre 后端已接入。
- 单测 236 项。

## v0.7.0 (2026-12-09)

- 配置层重构第一阶段: 工艺目录从 Python 常量迁到 `config/technologies/*.yaml`，
  主机信息放进 `config/hosts/*.yaml`；新增 `pex88/profile.py` 负责加载、深合并、
  `${...}` 插值、校验与 sha256 摘要。
- GF45 平铺键改为从 profile 投影；用户配置中若仍有旧键，首次加载自动迁移到
  `technologies.gf45.settings` 并备份 `config.json.bak.<时间>`。
- 任务记录新增 `profile` 段 (technology / host / digest / sources)。
- 行为与 v0.6.43 一致；新增 `tests/test_profile.py`，单测 231 项。

## v0.6.43 (2026-12-09)

- View details 中成功任务缺失的 `lvs/svdb` 行文案由 `deleted after success`
  改为 `auto-deleted`；docs 的 outputs / release-notes / glossary 同步。
- 单测 220 项。

## v0.6.42 (2026-12-09)

- Netlist size 在计划阶段即可显示降阶大小: `reduced_dspf_size()` 按内存渲染
  的 reduced DSPF 计字节，预览显示「源 → 降阶」，不再等到 Generate。
- View plans 的 State 支持 `done`: 成功生成视图后把 plan 缓存文件名、
  视图名、路径与时间写入 `<task>/reduction/applied.json`，该行显示绿色
  `done` (悬停看视图名与时间)；删除 plan 缓存时一并清除。
- 新增两项单测 (applied 状态与 reduced 大小)，单测 220 项。

## v0.6.41 (2026-12-09)

- 修复降阶计划的内存缓存忽略算法与地网: `_PLAN_CACHE` 的 key 之前只有
  job、源文件指纹、KCC、max_nodes、max_r_error 与 nets，不改 KCC 只换
  **Algorithm** 或 **Ground net** 时会命中旧计划，返回 "Plan ready
  (cached)" 且不写盘，View plans 因此看不到这些手动计划。现在 key 含
  `algorithm` 与 `ground_mode`。
- 新增单测 `test_algorithm_and_ground_change_the_cache_key`。
- 单测 218 项。

## v0.6.40 (2026-12-09)

- RC 对话框的默认视图名跟随降阶选项: 只要用户没有手动改过名字，修改
  **Top K CC**、**Algorithm** 或 **Ground net** 就即时重算
  `pex88_schrc_<alg>_<gnd>_k<KCC>_...`；手动编辑后锁定，清空输入框恢复自动。
  之前名字只在对话框首次打开时填一次，改了 KCC 仍显示 k3。
- 单测 217 项。

## v0.6.39 (2026-12-09)

- 兼容旧任务记录: `JobManager.get/list` 在读取时，若 `outputs.spf` 存在而
  `outputs.netlist` 缺失，就把 `spf` 作为 `netlist` 暴露给前端与下游；
  v0.6.37 及以前完成的 GF45 任务因此也能显示 **View RC results** 与
  **Generate schematic with RC**，不需要改写 job.json。
- 单测 216 项。

## v0.6.38 (2026-12-09)

- **GF45 的寄生/降阶入口与自动 plan**。
- GF45 任务成功后 `outputs` 增加 `netlist` (指向 `out/<cell>.spf`)；前端
  `hasParasiticSource` 因此恢复显示 **View RC results** 与
  **Generate schematic with RC**，与 T28/T12/GF22 一致。
- `parasitics.discover()` 增加 `out/` 扫描 (v2 布局)，GF45 与任何把网表
  放在 `out/` 的任务都能被查看器、降阶和自动 plan 找到。
- 自动 plan 失败处理: plan 接口在已有任务处于 `error` 时默认返回该错误，
  只有显式 `retry` 才重建；Web 手动点 Generate plan 带 `retry`，自动流程
  最多重试 3 次后写 `auto_plan_state=failed`，不再无限显示 `running 0/0`。
- 单测 215 项。

## v0.6.37 (2026-12-09)

- **失败任务收尾与 GF45 StarRC 路径修复**。
- 进度条: 条纹预估层只在 `queued` / `running` / `cancelling` 时渲染并播放
  动画; `done` / `failed` / `cancelled` 直接移除，失败只留红色实条。修复
  任务失败后进度条仍在滚动的问题。
- GF45: `query.cmd` 从 `decks/` 移到 `lvs/`。StarRC 按
  `CALIBRE_QUERY_FILE` 所在目录查找 `query_output_StarRC/`，之前两者分居
  两个目录，StarRC 在 `starrc` 阶段报 `Unable to open ... Design.devtab`
  (exit 255)。v0.6.36 布局改动的回归。
- 失败诊断改为英文 (非 Docs 区域英文-only): `details._analyze` 全部分支与
  `kb` 兜底文案按场景重写为英文，不再是从中文直译。
- 新增 `tests/test_no_cjk.py`: AST 扫描 `pex88/**/*.py` 的字符串常量
  (跳过 docstring)，发现 CJK 即 FAIL；`web/` 仍由 `test_ui_language` 守。
- `details` 里 GF45 的 `.spf`、`postsim.scs`、`.star_sum` 改走
  `_layout_path()`，v2 任务不再显示 `missing`。
- 单测 213 项。

## v0.6.36 (2026-12-09)

- **全工艺统一任务目录与工艺能力配置**。
- 任务目录 v2 扩展到 GF45/GF22: `new_task_dir` 默认即 v2，所有新任务都用
  `in/ pdk/ decks/ lvs/ out/ reduction/ logs/`。GF45 的 StarRC 产物改放
  `out/` (`.spf`、`.cc`、`.star_sum`、`.spice`、`postsim.scs`)，LVS 报告与
  summary、`query_output_StarRC/` 放 `lvs/`，生成的 `pex.lvs.cal`、
  `query.cmd`、`star.cmd` 放 `decks/`，`env.sh` 放 `logs/`。历史任务不搬迁，
  `paths` 同时识别两套。
- 修复 **Create post-view** 在 v2 任务上报
  `No DSPF netlist found for this job`: `views._source_file` 原先只拼
  `<task>/<cell>.<ext>`，现在依次读 `outputs.netlist`、`paths.netlist()` 与旧
  扁平位置；已完成的 v2 任务升级后可直接建视图，无需重跑。
- 工艺差异改为数据: 各工艺新增 `capabilities`
  (`netlist_ext`、`has_level`、`clean_svdb`、`starrc_outputs`)，
  `technologies.capabilities()` / `capability()` / `builtin_capabilities()`
  统一读取；`views`、`details`、`jobs` 与 `core.run_job` 不再按工艺名分支。
- View plans 去掉 `Source` 列 (接口仍返回 `source` 字段)，表格腾出宽度给 Setup。
- 文档同步: outputs/quickstart/release-notes 改为"全工艺 v2"。
- 单测 210 项。

## v0.6.35 (2026-12-09)

- **打包入口，不改变运行时行为**。
- 新增 `tools/package.sh`: 一条命令完成 `build_docs.py` 重建、`prepackage_check.sh`
  检查、打 tar 与打印 size/MD5；默认时间戳取自源码目录名，`--force` 才允许覆盖同名包。
  文档构建改为无条件执行，避免"改了 md 忘了重建"这一类漏步。
- 文档更新节奏定为**随下一次正式版本上线**，不做单独热更新。
- `docs/README.md` / `docs/zh/README.md` 的 Documentation map 全部改为
  可点击链接，点击直接跳转对应页，不必再到左侧目录里找。
- 左侧目录按使用路径重排: `readme` → `quickstart` → `cli` → `outputs`
  → `batch` → `postsim` → `parasitics` → `reduction` → `technologies`
  → `help` → `problem-library` → `admin` → `release-notes` → `api`
  → `glossary` → `rc-setup` → `about`。
- Quick Start 新增第 7 节 "Generate schematic with RC"，原 "Where outputs
  go" 顺延为第 8 节 (中文版同步)。
- 2026-12-09 部署 `/opt/pex88/v0.6.35`，`current` 已切换。

## v0.6.34 (2026-12-09)

- **文档扩充，运行时行为不变**。
- 新增 12 个专题页 (中英各一份): `cli`、`batch`、`outputs`、`postsim`、
  `parasitics`、`reduction`、`technologies`、`problem-library`、`admin`、
  `release-notes`、`api`、`glossary`；`docs.json` 由 5 页增至 17 页。
- `help.md` 由约 9 KB 拆成"症状索引 + 专题页"结构，只保留症状表、进度、
  日志与重置；寄生查看器与 RC 原理图章节改为链接对应专题页。
- Web 文档阅读器支持页内跳转: `docs-body` 拦截 `xxx.md` / `xxx.md#...`
  链接并调用 `loadDoc(id)`，不再打开 404。
- 新增 `tests/test_docs_pages.py` (3 项): 新页注册进 `build_docs.py` 的
  `ORDER`、中英文相对链接全部可解析、内链拦截代码存在。单测总数 204。
- `tools/prepackage_check.sh` 新增 docs 新鲜度检查: `docs/**/*.md` 的
  mtime 晚于 `web/docs/docs.json` 时直接 FAIL，避免把旧文档打进包。
- `tools/deploy_root_0634.sh` 的 inbox 归档循环改为 `if [ -f ]` 幂等写法；
  无匹配文件时不会让 `set -e` 提前退出。
- 2026-12-09 部署 `/opt/pex88/v0.6.34`，`current` 已切换；
  user1 8901 与 user2 8902 均返回 `Server: PEX88/0.6.34`，`/api/docs`
  17 页。v0.6.33 目录保留可回滚。

## v0.6.33 (2026-12-09)

- **View details → Outputs 标题**: 显示
  `Outputs (N files · X MB)`，统计整个 job 目录的递归文件数与字节数；
  软链按 1 个文件计、不计目标大小，避免把 PDK rules 算入任务体量。
- **共享问题库 3.1.0**: 新增 `calibre_rule_compile`，覆盖 Calibre 规则
  编译失败与 INCLUDE 打不开；修复步骤注明 T12 的 `DFM/` 必须留在 job
  根目录 (`dfm_device` 使用 `./DFM/variable_file`)。
- 单测 201 项通过 (1 项 Windows 符号链接权限跳过)。

## v0.6.32 (2026-12-09)

- **任务目录 v2 (T28/T12 新任务)**: 顶层归为 `in/ pdk/ decks/ lvs/ out/
  reduction/ logs/`；T12 额外保留 `DFM -> PDK` 链接，因为 `dfm_device`
  按 `./DFM` 解析内部 include。旧任务保持原布局，`paths.py` 同时识别两套。
- **成功后清理**: T28/T12 成功任务删除 `lvs/svdb` (T28 约 150 MB)、
  gzip `logs/run.log`、删除空 `sim/` 与 `.dspf2oa*` 临时目录；失败任务
  保留 svdb 与明文日志。View details 的 svdb 行显示
  `deleted after success`。
- **schrc KPI**: `Source C_total` / `Reduced C_total` 合并为
  `C+CC (source → reduced)`。
- **View details**: `Create post-sim view` 行新增 ghost `Open` 按钮，
  行为与任务卡 `Create post-view` 相同。
- 历史任务中 213 个复制的 rules/ptf/mipt 已换成 PDK 软链 (释放约 13.6 GB)。
- 单测 199 项通过。

## v0.6.31 (2026-12-09)

- **修复**: 删除一个 plan 缓存后，`_PLAN_TASKS` 里同参数的 done 任务仍被复用，
  再次 Generate plan 直接返回旧结果、不会重写缓存文件。删除接口现在先按文件
  读出 options，再弹出对应任务。
- 本版包含 v0.6.30 的全部改动 (Netlist size、View plans、View details/Outputs)。

## v0.6.30 (2026-12-09)

- **Netlist size KPI**: schrc 底部新增 `Netlist size`，主值
  `源 DSPF → 降阶 DSPF`；降阶值在生成后由 `/generate` 返回的
  `reduced_bytes` 回填，未生成时显示 —。plan 预览接口新增 `source_bytes`。
- **View plans**: red-head 新增按钮与 `#plans-modal`。`GET
  /api/reduction/<job>/plans` 返回磁盘缓存 (mtime/大小/options/totals) 与
  内存中 running 的 plan；每行 Apply 回填算法/地网/KCC/nodes/误差并加载，
  Delete 经 `ask-modal` 确认后调用 `POST .../plans/delete` 删除缓存。
  plan 缓存自本版起记录 `created` 与 `elapsed_sec`，旧缓存 Elapsed 显示 —。
- **View details**: schrc 步骤 detail 追加 `plans: N ready, latest alg/gnd Kx`
  (运行中再加 `1 running d/t`)；Outputs 增加 `reduction/`、`svdb/`、`logs/`
  三个文件夹 (递归大小) 与 `pex.deck`、`lvs.deck` 单文件。
- 单测 190 项通过 (新增 plan 列表/删除、目录产物与 UI 静态检查)。

## v0.6.29 (2026-12-09)

- **自动 schrc plan**: job spec 新增 `auto_schrc_plan`。Web 服务每 2 s 扫描
  已 Done 的 DSPF 任务，经本机 `/api/reduction/<job>/plan` 用默认设置
  (Auto / Keep RC / K=3 / 600 nodes / 25%) 启动 plan，任务卡与 job.json
  同步 `auto_plan_state` / done / total / current / error；服务重启后
  `running` 且 owner 已消失的任务会自动重跑。CLI `run` / `batch` 新增
  `--auto-schrc-plan`，`run --wait` 在进程内同步跑完 plan 再返回。
- **表单**: 移除 Virtual connect 只读字段，保留 `Configure LVS` 按钮 (按钮
  title 与行内小字显示当前 VC)；新增 DSPF 专用复选框
  `Generate schrc plan with default setup`，默认 On，按工艺写入
  `form_last.<tech>.auto_plan`。
- **schrc KPI**: `Nets reduced` 改名 `Processed Nets`；顺序改为 Processed
  Nets → Skipped nets → Nodes → C elements → R elements → Algorithm /
  ground → Source C_total → Reduced C_total → Max RC → R branches →
  CC pairs → Max R error。
- 单测 187 项通过 (新增 watcher、prefs、KPI 顺序与表单静态检查)。

## v0.6.28 (2026-12-09)

- **修复**: 全局 `h2 { color: var(--navy); }` 覆盖了弹窗头部标题的继承色,
  RC results (`#paras-title`) 与 schrc (`#red-title`) 都变成深蓝字写在深蓝底上,
  不可见。`.paras-head h2` 与 `.red-head h2` 显式补 `color: #fff`。
- 新增两条静态单测检查标题颜色 (总 176 项)。

## v0.6.27 (2026-12-09)

- **修复**: create post-view 弹窗的 `defaultViewName()` 仍保留 `tech !== "gf45"`
  特例，GF45 会预填 `pex88_dspf_nominal_p27C`，与后端 `default_view_name()`
  的 `pex88_dspf_tran_nominal_p27C` 不一致。前端改为同样在缺 level 时按
  `transistor` 补齐，并移除 HTML 里的旧占位默认值。
- 新增静态单测 `test_post_view_prefill_labels_gf45_level` (总 174 项)。
- 本版包含 v0.6.26 的全部改动 (新默认名、覆盖差异弹窗、成功弹窗)。

## v0.6.26 (2026-12-09)

- **默认视图名**: 反标视图改为
  `pex88_schrc_<alg>_<gnd>_k<KCC>_<format>_<level>_<corner>_p<temp>C`,
  例如 `pex88_schrc_a_rc_k3_dspf_tran_nominal_p27C`。降阶设置在前、后仿设置
  在后; 所有标注即使取默认值也写全。
- **GF45 level 标注**: `views.default_view_name()` 去掉 `tech_id != "gf45"`
  特例, GF45 后仿视图改为 `pex88_dspf_tran_nominal_p27C`; 旧 job spec 缺
  level 时按 `transistor` 补齐。已有视图不改名, 任务记录里的旧路径照常可用。
- **覆盖确认弹窗**: 新增 `#overwrite-modal`, 显示旧视图时间/大小/路径与
  `pex88_info.json` 新旧设置逐字段对比 (差异标红), Cancel / Overwrite;
  schrc 与 create post-view 共用同一套逻辑, 确认后直接覆盖, 不再需要第二次
  点击。z-index 1200, 位于 RC/schrc 对话框之上、Docs 之下。
- **schrc 成功弹窗**: 生成成功后改用 ok-modal, 列出 lib/cell/view、OA 视图
  路径、reduced netlist、artifacts、算法/地网/KCC 与视图文件数/大小。
- 单测 173 项通过; Web/CLI/UI 静态检查同步。

## v0.6.25 (2026-12-09)

- **进度文案**: job-meta-right 改为 `Step: 62% of LVS (2m13s EL, ~1m05s LE)`。
- **窗口标题**: RC results 标题为 `RC results — <cell>`; schrc 为
  `Generate schematic with RC — <cell>`; 工艺、角点、温度、job id 放副标题。
  schrc 的 plan API 新增 `job_meta`。
- **CC matrix**: 后端在截断耦合对之前生成 `coupling_matrix` (top 12 相关 net,
  完整 N×N, 不足 12 自动缩小); 前端直接使用, 格子不再因 200 对截断而缺值。
- **rules 瘦身**: T28 原始 PDK 的 `rules` 第 126 行 `/home/library/TSMC` 已由
  root 备份并改为 `/opt/pdk/TSMC` (备份
  `/root/backups/tsmc28-rules-20261209-010506`)。PEX88 在文件已无旧路径时
  改为 `_link_or_copy` (软链/硬链), T12 的 rules/rules.C/R/xact 也从复制改为
  链接; 每个 T28 job 不再产生 150 MB rules 副本。
- 新增矩阵与 rules 链接测试; 全量单测待打包检查。

## v0.6.24 (2026-12-09)

- 修复 POST 分派: `do_POST()` 对所有 handler 都按 `(path, body)` 调用, 但
  `/api/prefs`、`/api/run` 等简单路由的签名是 `(body)`, 导致提交任务返回
  `500 _post_run() takes 2 positional arguments but 3 were given`。
  现在 `_POST_ROUTES` 中的路由传 `body`, 只有 path-based actions 传
  `(path, body)`。
- 这是 v0.6.11 拆分路由表后遗留的回归, 影响 Web/CLI 后台提交; `--wait`
  进程内执行不受影响。

## v0.6.23 (2026-12-09)

- 修复 v0.6.22 的线程命名冲突: `ProgressReporter` 内部的停止事件原名
  `_stop`, 覆盖了 `threading.Thread._stop()`; job 结束时 `join()` 抛
  `TypeError: 'Event' object is not callable`, 可能带走 worker 线程。
  事件改名为 `_halt`, 新增线程 stop/join 回归测试。
- 8 项进度单测通过, 全量单测待打包检查。

## v0.6.22 (2026-12-09)

- **长阶段进度**: 新增 `pex88/progress.py`。每个运行中的 job 附带一个轻量
  reporter 线程, 读取 `logs/run.log` 的里程碑并按阶段区间给出估算进度:
  `progress_est` / `stage_frac` / `stage_source` / `stage_elapsed_sec` /
  `eta_sec`。无里程碑时用同类历史任务的中位时长 (存
  `~/.pex88/stats/stage_times.json`) 估算, 上限 92 %, 不会假装完成。
- 里程碑覆盖 LVS (`LICENSING` → `RULE FILE COMPILATION` → `LAYOUT/SOURCE
  DATABASE CONSTRUCTOR` → `DEVICE RECOGNITION` → `LVS completed`) 与 PEX
  (`Setup for PEX` → `WRITING TO PDB` → `Extraction complete`)。
- **界面**: 进度条实色部分只到真实检查点, 当前阶段叠斜纹动画估算段; 文字改为
  `LVS · 62% · 2m 13s elapsed (~1m left)`。View details 同步显示阶段估算。
- Docs `help` 中英双语补 "Job progress / 任务进度" 一节。
- 新增 `tests/test_progress.py` 7 项; 全量 167 项单测通过。

## v0.6.21 (2026-12-08)

- **schrc 弹窗**: red-head 右上角新增 `Docs` 按钮, 点击打开站内 Docs 并定位
  `rc-setup`; Docs 弹窗 z-index 1000 → 1300, 保证盖在 schrc 弹窗之上。
- **电容单位**: 界面统一以 fF 为下限, 不再出现 aF 或更小单位
  (1 pF 以下一律 `x.xxx fF`, 小于 0.0005 fF 显示 `0.000 fF`); schrc 与
  View RC results 共用 `PexFmt.C`。CSV 导出保持原始数值不变。
- **RC results KPI**: 顺序改为 R/C elements → Total C → Coupling C →
  Max path R → Max RC → Warnings; `Data quality` 更名 `Warnings`;
  `Coupling C` 显示 `58.1 % (12.3 fF)`, net 抽屉同步; KPI 网格 5 → 6 列;
  Nets 表头 `Coupling ratio` → `Coupling %`。
- 前端 JS 语法检查通过; 160 项单测通过, 代码后端未改。

## v0.6.20 (2026-12-07)

- **Fmax 细扫**: `rc-setup` 中英双语文档新增 1 ps 细扫结果与 Figure 5
  (`docs/assets/fig9_fmax_fine.png`)。代表 case: 全量 DSPF 18.18 GHz (55 ps)、
  `auto+rc+K3` 与 `tree+ideal+K0` 18.52 GHz (54 ps)、
  `ticer_sparse+rc_sparse+K0` 17.54 GHz (57 ps); 跨度 0.98 GHz (5.6 %),
  修正此前"Fmax 恒为 16 GHz、与设置无关"的粗网格结论。
- 表格新增细扫行; 推荐设置第 4 条与 Limitations 同步改为"1 ps 步长"。
- 仅文档变化, 代码与单测不变 (160 项)。

## v0.6.19 (2026-12-07)

- `rc-setup` 新增 "Simulation cost" 一节与 Figure 8: 墙钟、峰值内存、
  网表与 PSF 体积; Counter 反标 28.0–50.3 s、561–657 MB、170–185 MB。

## v0.6.18 (2026-12-07)

- Docs 图片最大 90 % 容器宽并居中; 每张图包链接, 点击在新标签打开原图。

## v0.6.17 (2026-12-07)

- `rc-setup` 扩为完整版 (15×4 矩阵、Fmax、拓扑散点、推荐设置、局限), 共 7 图。
- Docs 支持 `docs/assets/` 图片, 构建时复制到 `web/docs/assets/`,
  新增 `/docs/assets/<name>` 路由 (只放行图片扩展名)。

## v0.6.16 (2026-12-07)

- **站内文档**: 新增中英双语 `rc-setup` 页 (RC 设置对比结论与推荐设置)，
  `docs/rc-setup.md` + `docs/zh/rc-setup.md`，登记进 `tools/build_docs.py`。
- 汇总 v0.6.14/v0.6.15 的行为: 视图元数据 `pex88_info.json`、overwrite 差异弹窗、
  `work_root` 允许读取他人 job 时把 dspf2oa 工作目录放到调用方可写位置。

## v0.6.15 (2026-12-07)

- `create_dspf_view` / `create_rc_view` 新增 `work_root`。
- 反标视图生成不再要求对任务目录有写权限。

## v0.6.14 (2026-12-07)

- 每个 post-view 与 `schrc_*` 反标视图写 `pex88_info.json`。
- overwrite 弹窗显示旧视图摘要与逐字段差异，旧视图提示元数据缺失但可继续。

## v0.6.13 (2026-12-07)

- **反标视图默认名**: `sch_<后仿名>` 改为
  `schrc_<后仿名>_<alg>_<gnd>_k<KCC>`。
- 短码: 算法 `a` auto / `s` star / `t` tree / `k` k-star /
  `x` TICER sparse；地网 `rc` / `rs` Simplify R / `id` Ideal ground；
  `k3` 为 Top K CC = 3。
- 所有设置 (含默认值) 都写进名字，同一后仿视图的不同算法/地网/KCC
  组合自然得到不同视图，便于并排比较，不再互相覆盖。
- 示例: `schrc_pex88_dspf_gate_nominal_p27C_a_rc_k3`、
  `schrc_pex88_dspf_tran_rcworst_p27C_t_id_k2`。
- Web 预填、check-view、CLI default、legacy `schematic` 全部同步。
- 单测 154 项。

## v0.6.12 (2026-12-07)

- **反标算法选项**: `Algorithm` = `auto` / `star` / `tree` / `kstar` /
  `ticer_sparse`；plan 弹窗与 CLI (`--algorithm`) 均可选。
- **Tree**: 端子 MST + 全局最小二乘缩放，R ≈ 引脚数 - 1，适合多引脚
  数字网。
- **k-star**: 按等效 R 做最远点采样聚类，每簇一个星心，簇间用 MST 骨架。
- **TICER sparse**: 消元后每点只保留最强若干条边，再补最大生成树保证
  连通，边数可控。
- **地网选项**: `Ground net` = `rc` (保留完整 RC，默认) / `rc_sparse`
  (保留 RC 但化简 R) / `ideal` (每引脚 1 mΩ 并到星点，忽略地网 RC)。
- **Auto**: ≤8 引脚用星形，9–32 引脚用 TICER sparse，>32 引脚用树模型；
  树模型两两 R 误差 > 50 % 时自动回退 TICER sparse。
- **误差口径**: 树/k-star 报告两两有效 R 误差，分母按最大 R 的 1 % 设
  下限，避免近零电阻把百分比放大到上千。
- **计划缓存**: 格式升到 v3，`algorithm` 与 `ground_mode` 进入缓存键与
  options。
- 实测 T28 Counter 8bit (295 net, 32,206 R): 默认 `auto/rc` 43,831 R；
  `auto/rc_sparse` 16,107 R；`auto/ideal` 13,456 R；`tree/ideal` 4,303 R；
  `kstar/ideal` 4,303 R。VSS 1441 引脚，默认模式仍保留 31,816 R。
- 单测 153 项。

## v0.6.11 (2026-12-07)

- **net 独立窗口记忆位置与大小**: 新增 `window-state.js`，所有 net 窗口
  共用一套几何信息 (localStorage)；Open window 按上次的 left/top/width/
  height 打开，并按当前屏幕可用区域夹取；窗口 resize 与关闭时保存。
- **后端路由拆分**: `web.py` 的 326 行 `do_POST()` 拆成路由表
  (`_POST_ROUTES` / `_POST_ACTIONS`) 与 14 个 `_post_*` handler；URL、
  请求体、JSON 字段与状态码不变。
- **前端拆分**: `app.js` 拆为 `app-core.js` (表单与偏好)、`app-jobs.js`
  (任务卡与弹窗)、`app.js` (URL 预填、绑定与启动)；`fmtC` / `fmtR` /
  `fmtPct` 合并到 `fmt.js` (`PexFmt`)。
- **缓存与日志**: summary 缓存补 `parser_version` / `pex88_version`；
  缓存写入失败改为告警并继续，不再让分析请求失败；计划缓存损坏或写入
  失败在 stderr 留下带时间戳的 warning；修复 `reduction.js` 源码中的裸
  NUL 字节。
- **HTTP 加固**: 请求体上限 8 MiB；token 用 `hmac.compare_digest` 比较；
  响应统一加 `X-Content-Type-Options: nosniff`、`Referrer-Policy:
  no-referrer`、`X-Frame-Options: SAMEORIGIN`。
- **GDS 与版图**: TEXT/NODE/BOX 元素与元素截断写入 warning；版图 SVG
  增加 16 项内存缓存，重复 Layout 切换不再重新展开 GDS。
- 单测 145 项。

## v0.6.10 (2026-12-07)

- 寄生分析缓存 `PARSER_VERSION` 升到 4，强制重建带 `c_edges`、总节点数
  与总 C 数量的 summary；避免升级后旧缓存缺少新字段。
- 单测 137 项。

## v0.6.9 (2026-12-07)

- **Open window 改为整块 drawer**: 按钮从 RC topology 工具栏移到
  net drawer 标题栏；新窗口打开完整 net 明细（`paras-window.html`），
  保留 term 选择、coupling 跳转、topology 缩放与 Layout 背景。
- **View RC results 增加 R/C 数量**: 总览 KPI 增加总 R/C 元素数与节点数；
  Nets 表增加 C count 列；net drawer 标题显示当前 net 的 R/C/节点数；
  nets CSV 增加 `c_edges`。
- **修复 term 点击后 drawer 回到顶部**: 重绘前后保存并恢复
  `.paras-drawer-scroll` 的 scrollTop。
- **Plan 增加反标前后对比**: 每个 net 显示节点数、R 数、C 数、R_path、
  RC 估算的 source → reduced 值；总览 KPI 显示总节点/R/C/最大 RC 的
  压缩比与误差。
- 计划缓存格式升到 v2，旧缓存自动失效。
- 单测 137 项。

## v0.6.8 (2026-12-07)

- 为 GF45 补上 `45spclo.layermap`，RC topology 的 **Layout** 背景在
  GF45 上也只画 OD/PO/CO/M*/VIA* 关键层，不再回退为全部层。
- 单测 135 项。

## v0.6.7 (2026-12-07)

- 修复 T28/T12 的 `layer_map` 读取位置：工艺条目的路径在
  `settings.layer_map`，v0.6.6 只查顶层键，导致关键层过滤回退为“全部
  层”。现在 OD/PO/CO/M*/VIA* 白名单正常生效。
- 单测 135 项。

## v0.6.6 (2026-12-07)

- **Generate plan 结果落盘**: 每个 job + 参数组合写
  `<task_dir>/reduction/plan_<hash>.json.gz`。gzip JSON，含
  `cache_version`、PEX88 版本、DSPF 路径/mtime/size 与完整
  `ReductionPlan`。服务重启后直接加载，295 net 的 T28 Counter 从
  34 s 重建降到约 0.1–0.3 s。全部参数组合保留，不自动删除。
- **RC topology 鼠标中心缩放**: 滚轮缩放以鼠标位置为锚点，不再围绕
  左上角缩放。
- **RC topology 工具栏**: 右上角新增 **Layout**、**Fit**、**Open window**。
  Fit 恢复初始视野；Open window 在独立浏览器窗口打开当前拓扑。
- **GDS 版图背景**: 新接口
  `GET /api/parasitics/<job>/layout?x0=...&y0=...&x1=...&y1=...` 从任务
  `in/<cell>.gds` 解析 BOUNDARY/PATH/SREF/AREF，按 PDK layermap 只保留
  OD、PO、CO、M*、VIA* 的 drawing 层，按层着色、15% 填充透明度输出 SVG，
  与 DSPF 节点坐标严格对齐。无 GDS 或解析失败时只显示 RC 拓扑。
- 单测 135 项。

## v0.6.5 (2026-12-07)

- **反标默认视图名改为后仿视图名加 `sch_` 前缀**:
  `sch_pex88_dspf_<level>_<corner>_p<temp>C`。不再插入 `rc_`，因此
  T28 counter 的默认名是 `sch_pex88_dspf_gate_nominal_p27C`，与后仿
  `pex88_dspf_gate_nominal_p27C` 一一对应。
- **生成前每次都检查同名视图**: 无论是否已确认过，点击
  **Generate schematic with RC** 都先调用 `check-view`。目标相同且已存在
  时弹 warning 并显示路径/时间/大小，按钮变为 **Overwrite schematic
  with RC**；第二次点击才覆盖。改变 Library、Cell、cds.lib 或 view name
  都会重置确认状态。
- 单测 128 项。

## v0.6.4 (2026-12-07)

- **修复星形降阶的 pin 悬空**：当某个 pin 恰好落在星形中心时，最小二乘
  给出的支路电阻为 0 Ω，旧代码把该支路丢弃，反标网表中这个 pin 与
  `RC_<net>_STAR` 之间没有任何连接。T12 `tutorial_design_inv_small` 的
  输出 Y 因此悬空，反标仿真 VOUT 恒为 0。现在 0 Ω 支路写为 1 mΩ 连接
  线，pin 始终连到星形节点。
- 新增回归单测 `test_zero_branch_pin_stays_connected`；降阶单测 14 项全过。
- 同名视图 warning 框移到 **Generate schematic with RC** 按钮上方，按钮
  文案与 hint 和 **Create post-view** 保持一致。
- 单测 127 项。

## v0.6.3 (2026-12-07)

- **Generate schematic with RC** 遇到同名视图不再直接拒绝：先调用
  `/api/reduction/<job>/check-view` 检查，弹 warning 框显示路径、时间与
  大小，按钮变为 **Overwrite schematic with RC**，用户确认后才覆盖；改
  view name 会重置确认状态。与 **Create post-view** 的交互一致。
- 新增 `views.inspect_dspf_view()` 与
  `reduction_schematic.inspect_rc_view()`，供前端只读检查目标视图。
- 单测 126 项。

## v0.6.2 (2026-12-07)

- Web 与 View details 入口统一改回 **Generate schematic with RC**，与用户
  熟悉的旧入口一致；底层仍用 `dspf2oa` 生成 reduced DSPF 视图。
- reduced 视图默认名加 `sch_` 前缀：
  `sch_pex88_dspf_<level>_<corner>_p<temp>C`，表示前仿视图；
  全量 PEX 后仿视图仍是 `pex88_dspf_...`。
- 修复进度条全空：`#red-progress-fill` 补上 `red-progress-fill` class，
  宽度和填充色才能生效。
- 修复 **Reduced nets** 表格列错位：Terms / Cg / CC / R path / Max R err
  表头与数值统一右对齐，使用等宽数字。
- 单测增至 125 项。

## v0.6.1 (2026-12-07)

- 修复 `pex88 rc-view` 成功后返回体缺少 `path` 导致的 `Error: 'path'`；
  `create_rc_view()` 同时归一化 `view` / `path`，与旧 `schematic` 命令的
  返回结构保持一致。
- 实测 `pex88 rc-view` 在 T12 `tutorial_design_inv_small`、rcworst、
  transistor 级任务上生成 `pex88_rc_dspf_tran_rcworst_p27C`：`design.dspf`
  含 18 个 R、18 个 C 和完整 X 器件段，`dspf2oa` 产出 `layout.oa` /
  `detailed_rc.oa` / `data.dm`。
- 单测 121 项。

## v0.6.0 (2026-12-07)

- 路线 2: **Generate RC view (DSPF)** 改为把 `reduced.dspf` 交给 `dspf2oa`
  生成 OA DSPF 视图，ADE 可直接实例化。降阶 DSPF 保留原器件 instance
  section 与未降阶 net，是完整可仿真网表，不再依赖 `spiceIn` 的 R/C 草图。
- 新增 `views.create_dspf_view()` 与 `pex88 rc-view` / `rc-view-batch`；
  视图名默认 `pex88_rc_dspf_<level>_<corner>_p<temp>C`，与完整 PEX DSPF
  视图 (`pex88_dspf_...`) 区分。
- Web 任务卡与 View details 的入口改名为 **Generate RC view (DSPF)**；
  生成结果记录到 `rc_view` / `rc_view_path` / `rc_view_time`。旧
  `sch_...` 视图与 `pex88 schematic` 命令保留为 legacy，不再作为默认路径。
- 单测 121 项。

## v0.5.6 (2026-12-07)

- 支持 DSPF 顶层 `.subckt` 的 `+` 续行：先拼接逻辑端口列表，再按 CDL 顺序
  重写为单行；修复大端口数 cell 的 `Create view failed: DSPF .subckt spans
  multiple lines`。
- 单测 119 项。

## v0.5.5 (2026-12-07)

- TICER 内部按消元节点数回报进度 (每 250 个节点)，长 net 不再长时间停在
  同一 done/total；弹窗显示 `net: removed/initial nodes`。
- 新增 `tools/prepackage_check.sh`: 版本一致性、单测、Web/CLI 导入、
  `reduce` / `schematic` / `schematic-batch` 入口帮助与 CRLF 检查。
- 单测 118 项。

## v0.5.4 (2026-12-07)

- Web 弹窗不再自动预览: 打开后由用户点 **Generate plan** 才开始降阶。
- 计划改为后台线程执行，返回 `POST/GET /api/reduction/<job>/plan` 进度；
  弹窗显示已完成/总 net 与当前 net 的进度条，关闭弹窗不终止后台任务。
- 重新打开同一任务会恢复进度或已完成的计划；计划运行中禁止生成。
- View details 末尾新增 **Generate schematic with RC** 步骤 (仅 DSPF)，
  点 **Open** 直接打开生成弹窗。
- 单测 117 项。

## v0.5.3 (2026-12-07)

- 星形节点名去重: 两个 net 名清洗后相同 (`A/B` 与 `A:B`) 时追加序号，
  避免生成网表把两个 net 接到同一个星形节点。
- 生成原理图前检查是否至少有一个 net 降阶成功；全跳过时明确报错。
- 修正弹窗重开后 View name 输入框可能残留 disabled 状态。
- 单测 114 项。其余同 v0.5.2。

## v0.5.2 (2026-12-07)

- 修正 `pex88/reduction/__init__.py` 未导出 `build_plan_cached`，导致
  `pex88 schematic-batch` 报 `AttributeError`。
- 其余同 v0.5.1。

## v0.5.1 (2026-12-07)

- 修正 GF22 等 DSPF 的接地节点: 当 `GROUND_NET` 为 `0` 而 CDL 有 `VSS` 引脚时，
  Cg 接到 `VSS` 端口，避免生成子电路时地引脚悬空。
- 修正在线预览的 `cached` 标志: 第二次相同参数的预览会标记 `cached: true`。
- 其余同 v0.5.0。

## v0.5.0 (2026-12-07)

- 新增树形/TICER 降阶回退: 星形拟合失败或节点数超过 `--max-nodes` 的 net
  改为逐点消元，保留端子间有效 R 与总 C；bgr 已从 268/306 提升到 304/306
  个 net 可降阶 (仅 VSS 因 27968 节点超过 12000 输入上限而跳过)。
- 新增 `pex88 schematic <job_id>`: 用 `spiceIn` 在目标库生成
  `sch_<post-view>` OA 原理图 (1 Cg + K CC + pin R)，同名视图拒绝覆盖。
- 新增 `pex88 schematic-batch --jobs ... --lib --cell --cdslib`: 同 cell
  多角点各生成一张原理图，共用目标库与映射。
- Web 任务卡新增 **Generate schematic with RC**: 弹窗先预览降阶规模、
  每 net 拓扑与跳过原因，再生成；支持 **All corners of this cell**。
- 降阶计划在 Web 进程内按 job + 参数缓存，预览与生成不重复计算。
- `spiceIn` 自动生成的 `top` cell 在成功后清理，不污染目标库。
- 单测 112 项通过 (新增计划缓存测试)。

## v0.4.1 (2026-12-07)

- 修正 `reduced_c` 统计: 每个 net 的 Cg 已扣除两侧共享 CC，汇总时按耦合列表全量加回，
  与 `source_c` 对齐。
- 其余同 v0.4.0。

## v0.4.0 (2026-12-07)

- 新增 `pex88/reduction/` 与 `pex88 reduce <job_id>`: DSPF/SPF 端子级 RC 降阶，
  输出 `reduced.dspf`、`reduction.json`、`reduction.csv`、`mapping.csv`。
- 每个 net 默认 1 个对地 C、Top-K 跨网 CC、pin 串联 R；K 默认 3。
- 支持近零电阻端子合并、负元件/奇异矩阵告警、星形 R 误差门禁。
- 不运行任何电路仿真；校验只做 RC 图层的 R/C/Elmore 数值检查。
- 新增 `tests/test_reduction.py` 5 项，单测共 108 项通过。

## v0.3.3 (2026-12-07)

- RC 查看器基础字号从 14 px 调到 18 px；表格 15 px、辅助说明 14 px、
  KPI 数值 24 px、拓扑标签 12 px，矩阵与抽屉尺寸同步放大。
- 其余同 v0.3.2: 界面英文-only、PTF 链接暂存。
- 单测 103 项通过。

## v0.3.2 (2026-12-07)

- RC viewer 界面文案全部改为英文；中文只保留在 Docs 文档中心。
- T12/xACT 任务的三份 PTF 改为硬链接暂存，跨文件系统时自动回退软链，
  最后才复制；单个任务目录从约 128 MiB 降到约 38 MiB。
- `tools/bump_version.sh` 修正 README 标题与 `server_version` 的替换规则。
- 新增 2 项硬链接暂存单测，单测共 102 项通过。

## v0.3.1 (2026-12-07)

- DSPF/SPF 已完成任务的入口按钮由 `View 寄生情况` 改为 `View RC results`，
  中英文文档同步；页面标题与功能不变。
- 修正 `tools/bump_version.sh` 写坏 `server_version` 的问题，版本号统一为 0.3.1。

## v0.3.0 (2026-12-07)

- 新增 **View 寄生情况** 只读分析视图，面向已完成的 DSPF/SPF 任务。
- 新增 `pex88/parasitics/` 包: DSPF/SPF 解析、单位换算、C/R 指标、
  耦合对、RC 拓扑、缓存与 CSV 导出；不修改 task 目录或 job 状态。
- 新增 Web API: `/api/parasitics/<job_id>`、`/nets`、`/net`、`/coupling`、
  `/export`；新增 `pex88 parasitics <job_id> [--net] [--json]` CLI。
- Web 端新增全屏寄生视图: 总览 KPI、Top net 排名、C–R 散点、网络表、
  耦合矩阵、单 net 抽屉、RC 拓扑与两点路径电阻。
- 仅支持 DSPF/SPF；SPECTRE/CALIBREVIEW 任务当前没有 DSPF 旁路文件，
  按钮不出现。
- 新增 12 项 `tests/test_parasitics.py` 测试，单测共 100 项通过。

## v0.2.6 (2026-12-06)

- About 的 Contact 一节补上维护人信息: `YiDingg, dingyi233@mails.ucas.ac.cn`；
  中英文两篇同步，其它联系信息与 issue 地址留待后续补充。

## v0.2.5 (2026-12-06)

- 文档语言按钮改为动作文案，消除歧义: 当前英文时显示 `切换为中文`，
  当前中文时显示 `Change to English`；模态与独立 `/docs` 页同步。
- 按钮加 `white-space: nowrap`，长文案不换行。

## v0.2.4 (2026-12-06)

- 站内文档支持中英双语: 英文 `docs/*.md` + 中文 `docs/zh/*.md`，四篇
  (README / Quick Start / Help / About) 均有完整译文。
- `tools/build_docs.py` 输出 `{id, titles:{en,zh}, html:{en,zh}}`；缺一篇时
  回退英文。
- `pex88/docs.py` 索引返回 `titles` 与 `langs`，取文返回双语 `html`；
  旧版单语言包在运行时归一为 `{"en": ...}`。
- 文档模态与独立 `/docs` 页头部新增 `中文` / `EN` 按钮；默认按浏览器语言，
  `localStorage` 记忆，`?lang=en|zh` 可强制。
- 新增 `tests/test_docs.py` 双语、旧格式回退与坏载荷测试，单测共 88 项通过。

## v0.2.3 (2026-12-06)

- 新增站内文档中心: `docs/README.md`、`quickstart.md`、`help.md`、`about.md`；
  `tools/build_docs.py` 在发布时预渲染成 `web/docs/docs.json`，运行时零 Markdown 依赖。
- Web 右上角新增 **Docs** 按钮，打开全屏模态 (左侧导航 + 内容区)，支持 `F1`、
  `Esc`、`?doc=<id>` 深链接；模态内 **Open full docs** 打开独立 `/docs` 页面。
- 新增 `GET /api/docs` 与 `GET /api/docs/<id>`；`/docs` 与 `/docs/<id>` 提供独立文档页。
- 文档只读白名单 (`readme/quickstart/help/about`)，不允许路径穿越。
- 新增 `tests/test_docs.py` 3 项，单测共 86 项通过。

## v0.2.2 (2026-12-06)

- SPECTRE 视图改为 ADE 可实例化: 先按 CDL `.SUBCKT` 重排 Spectre 顶层
  `subckt ... ( ... )`，再调用 `cdsTextTo5x -LANG spectre` 生成 `netlist.oa`
  OA shadow；视图同时保留 `netlist`、`.spectre.pex`、`.spectre.pxi` 和
  `spectre.scs`，命令行 include 仍可用。
- `cdsTextTo5x` 缺失或失败时回退为纯文本视图，结果标记 `ade_ready=false` 与
  `ade_error`，不影响 CLI 使用。
- 不生成 symbol 视图；UI 下拉标签 `SPECTRE (CLI-only)` 改为 `SPECTRE`。
- `inspect` 对 SPECTRE 优先把 `netlist.oa` 当作 master；已存在/大小/覆盖判断同步。
- 实测同一 cell: `dspf2oa` 中位 0.656 s，`cdsTextTo5x` 中位 0.542 s。
- 新增 4 项单测 (Spectre 括号端口重排、同序、集合不一致、cdsTextTo5x 与回退)，
  单测共 83 项通过。
- 现有 `pex88_spectre_*` 视图不自动重建；覆盖创建后才带 `netlist.oa`。

## v0.2.1 (2026-12-06)

- DSPF 后仿视图创建时按 CDL `.SUBCKT` 的端口顺序重排顶层 `.subckt`，再调用
  `dspf2oa`。修复 T12 提取网表 `VDD VSS Y A` 与原理图符号 `A VDD VSS Y` 顺序不同、
  Spectre 按位置连接导致电源/地/输入/输出错位的问题。任务目录里的原始 DSPF 不改，
  重排副本放在 `.dspf2oa/<cell>.ordered.dspf`。
- 端口集合校验: DSPF 与 CDL 端口集合不一致时拒绝创建视图并列出 missing/extra；
  顺序不一致时自动重排，结果里返回 `port_order`，创建成功弹窗显示
  `Ports reordered to CDL: ... -> ...`。
- SPECTRE 视图创建时同时复制 `<cell>.spectre.pex` 与 `.spectre.pxi`，修复
  Spectre 报 `SFE-868: Cannot open the input file`。
- 新增 `tests/test_view_ports.py` 5 项，单测共 79 项通过。
- 现有 `pex88_*` 视图不自动重建；需要新顺序时用 Create post-view 覆盖创建。

## v0.1.31 (2026-12-06)

- Virtuoso 菜单项 `Run StarRC PEX...` 改为 `Run PEX88...`，避免在 T28/T12/GF22
  任务下仍暗示 StarRC (GF45) 流程。
- 菜单 banner 版本同步为 `0.1.31` / `2026.12.06`，重新 `load` 后可据此确认。
- Output root 默认仍固定 `/work/<user>/PEX88`。

## v0.1.30 (2026-12-06)

- Open folder 在 Web 服务没有 `DISPLAY` 时不再直接失败：扫描 `/tmp/.X11-unix/X*`，
  选本账号 (socket 属主 = 当前 uid) 编号最大的 X 会话，补 `DISPLAY` 与
  `~/.Xauthority` 后调用 `xdg-open`。适用于 `pex88 serve` 从 SSH 启动的场景。
- 找不到本账号的 X socket 时才返回手动打开提示。
- 任务卡按钮 `Create post-sim view` 缩短为 `Create post-view`。
- 新增 `tests/test_open_folder.py` 3 项，单测共 74 项通过。

## v0.1.29 (2026-12-05)

- 修复 Virtuoso 菜单打开 PEX88 时 Technology 不跟随、预填字段覆盖旧工艺记忆的问题。
- `skill/pex88_menu.il` 增加 Technology 下拉 (`auto/gf45/t28/t12/gf22`)，默认 `auto`；
  Output root 默认改为 `/work/<user>/PEX88`。
- `skill/pex88_launch.sh` 接收第 6 个参数 `tech`，非 `auto` 时写入 URL 的 `tech=`。
- Web 新增 `GET /api/infer-tech?lib=&cdslib=`：优先读库目录 `data.dm` 的 `techLibName`，
  失败时按 lib/cdslib 路径匹配 (`tsmcN12`/`tsmcN28`/`cmos22fdsoi`/`45spclo`)。
- `prefillFromUrl()` 改为 async：先确定 Technology 并 `applyTechnology()`，再回填字段；
  无法推断时显示警告并设置 `prefillGuard`，预填字段写入任何 `form_last` 前都被抑制。
- 切换 Technology 时，若处于 `prefillGuard`，不再保存被预填污染的旧工艺快照。
- 新增 5 项 `infer_technology` 单测，总 71 项通过。
- 按用户要求暂不清洗 user2 已有的串写记忆。

## v0.1.28 (2026-12-05)

- 修复共享安装脚本 `tools/install-user.sh` 的 CRLF 换行：在 Linux 上 `set -euo pipefail`
  会被读成 `pipefail
` 而直接失败，导致 `install.sh` 无法运行。
- 全仓 `.sh` / `.py` 统一为 LF；功能无变化。
- 这是部署 v0.1.27 到 `/opt/pex88` 时实测发现的问题。

## v0.1.27 (2026-12-05)

- View details 的阶段详情在 `max N CPUs` 之外增加 `effective X cores`：
  取该阶段日志里 REAL TIME 最大的 `CPU TIME / REAL TIME` 记录，反映真实平均
  并行度。示例: T28 AND 的 LVS `max 16 CPUs, effective 0.2 cores`，PHDB
  `max 2, effective 0.6`；GF22 bgr 的 extract `max 8, effective 2.7`。
- 这样能区分“许可允许 16 核”和“这一阶段实际只跑了一两核”。

## v0.1.26 (2026-12-05)

- View details 的每个 Calibre 阶段追加 `max N CPUs`，取自 `logs/run.log` 里
  Calibre 的 `PROCESSOR COUNT` / `Base products running on N cores`；可直观看到
  LVS/提取用了几核、PHDB/PDB 是否单核。
- Threads 输入框下方增加说明：Threads 只是 `-turbo` 上限；PHDB/PDB 与小设计
  可能仍为单核。
- PHDB/PDB 的 `-turbo` 实测 (T28 AND, 16 线程): 两条命令都接受该参数，但
  PHDB 仍是 CPU 7 s / REAL 17 s、耗时 36 s (不加时 28 s)；PDB CPU 4 s /
  REAL 14 s，均无提速。因此没有把 `-turbo` 加进 PHDB/PDB 的固定命令，避免
  无谓占用许可。
- 单测 66 项，新增阶段 CPU 统计解析。

## v0.1.25 (2026-12-05)

- View details → Outputs 的尺寸单元格支持两行：Post-sim view 现在显示
  `N files` 与文件夹递归总大小 (B/KB/MB/GB) 两行，居中排版；其它文件行仍是单行。
- `_fmt_bytes()` 对目录改为递归统计文件数与字节数，并抽出 `_human_size()`。
- 单测 65 项，新增“Post-sim view 文件夹两行尺寸”。

## v0.1.24 (2026-12-05)

- T28 / T12 / GF22 的 Temperature 字段由隐藏改为显示，范围 -40..200 °C，默认 27 °C；
  后端原本就向 Calibre deck 写 `PEX EXTRACT TEMPERATURE <temp>`，这次只放开 UI。
- Temperature 纳入按工艺的表单记忆 (`form_last.<tech>.temp`)，切换工艺、重载页面、
  Apply setup 都会恢复；CLI 仍不读写这份记忆。
- 开放前小样本验证 (27 °C → 85 °C，同一 GDS/CDL，其余参数不变):

  | 工艺 / 单元 | R 元素改变数 | R 中位比值 (85/27) | C |
  |---|---|---|---|
  | T28 AND | 204 / 209 | 1.091 | 不变 |
  | T12 inv_small (gate, rcworst) | 100 / 102 | 1.016 | 无 C 元素 |
  | GF22 bgr (FuncRCmax) | 113955 / 114289 | 1.098 | 无 C 元素 |

  三份 DSPF 头均为 `Circuit Temperature: 85C`，证明温度指令生效且未被角点 tech
  文件覆盖；T12 的 rcworst 温度响应明显小于 T28/GF22 (中位 +1.6 %)，未见异常放大。
- 单测增至 64 项，含“四工艺都显示温度”“坏温度值被忽略”。

## v0.1.23 (2026-12-05)

- 任务卡在 **Open folder** 与 **View details** 之间新增 **Apply setup**：按该 job 的
  `spec` 回填 Technology、Format、Level、Corner、Cell、Library、View、CDL view、
  cds.lib、GDS/CDL、Output root、Task dir、POWER_GROUND_NETS、Threads、Temperature、
  LVS Virtual connect 与库模式/GDS+CDL 模式。
- Apply setup 会先把旧工艺的待保存内容冲刷，再把该 job 的 setup 写入目标工艺的
  `form_last` 并更新 `last_technology`；CLI 任务也可用，因为这是显式的用户操作。
- cell 名自绘滑块由 2 px 加粗到 3 px，颜色仍为 `#c9d5df`，仅悬停/滚动时显示。
- 新增单测 `CliIsolation`：确认 CLI `run` 不创建/修改 `form_last` 与
  `last_technology`，只有显式 `--lvs-virtual-connect` 才写 `lvs_last`。

## v0.1.22 (2026-12-05)

- cell 名滚动条改为自绘：原生 `::-webkit-scrollbar` 完全隐藏，DOM 中画 2 px
  轨道与滑块，仅在悬停 cell 名或滚动时显示，位置与长度随 `scrollLeft`
  实时同步；`line-height: 20px` 保证 2 px 落在整数像素上，不再被抗锯齿冲淡。
- 修复 Setup 表单记忆串工艺：切换 Technology 前先抓取旧工艺快照并立即提交，
  再保存新工艺；Browse 选中 cds.lib 后立即保存 (原先不触发 input 事件)；
  防抖中的待发快照在切换时先冲刷，避免被新请求取消。
- 目标工艺没有保存值时按既定口径保留当前输入。
- `index.html` 给 `app.js` / `style.css` 自动加 `?v=<版本>`，升级后浏览器不再继续用旧的
  JS/CSS 缓存 (此前滚动条改了却看不到，疑似就是缓存)。

## v0.1.21 (2026-12-05)

- cell 名原生滚动条由 2 px 缩到 0.75 px，滑块颜色调淡为 `#e1e7ec`，悬停/滚动时 `#c9d5df`；接受 Edge 可能仍常显。

## v0.1.20 (2026-12-05)

- 任务卡 cell 名的横向滚动条改为默认透明、仅悬停或滚动时显示 2 px 浅灰细条。
- View details 的 Steps 末尾始终增加 **Create post-sim view** 步骤：已创建显示
  Done、时间与视图名，未创建显示 pending / not created yet；Outputs 仅在创建
  成功后增加 Post-sim view 行 (路径 + 文件数)。
- Create post-sim view 成功后关闭 OK 提示时，自动关闭创建视图弹窗并回到 job
  列表；点 OK 按钮或点遮罩关闭都生效。

## v0.1.19 (2026-12-05)

- 四种工艺的 DSPF Create post-sim view 改为“同名 OA DSPF + design.dspf”：
  先用 `dspf2oa` 在临时视图生成 OA smart view (`layout.oa`、`detailed_rc.oa`、
  `data.dm`，`master.tag` 指向 `layout.oa`)，成功后再把临时视图换到目标名，
  并把任务的 DSPF 文件复制回同一目录。生成失败时旧视图保持不动。
- Maestro/ADE 可直接实例化 OA 视图，命令行 Spectre 可用
  `dspf_include ".../design.dspf"`。
- GF45 的 StarRC SPF 也通过 `dspf2oa` 生成 OA；已用 stacked_driver 的 SPF
  实测可解析。

## v0.1.18 (2026-12-05)

- 提取格式下拉中的 `SPECTRE` 改名为 `SPECTRE (CLI-only)`：该格式只适合命令行
  仿真或 include，不是 Maestro/ADE config 可直接实例化的 OA 视图。
- 调研结论：OA DSPF smart view 不能被 Spectre 直接读取，但同一视图目录里保留的
  `design.dspf` 可用 Spectre 的 `dspf_include` 直接仿真。

## v0.1.17 (2026-12-05)

- 任务卡的 job path 行过长时可横向滚动，滚动条隐藏 (鼠标滚轮在行内直接横移)；
  列表重建时保留滚动位置，并保留整条路径的 tooltip。

## v0.1.16 (2026-12-05)

- 修复 T28/T12 含固定无源器件 (rupolym、cfmom_2t 等) 的单元在 LVS 阶段报
  `ERROR: Source could not be read` / `No matching ".SUBCKT"` 的问题：
  导出 CDL 后自动插入 `.INCLUDE "<任务目录>/source.added"`，让 PDK 提供的
  器件空子电路参与网表编译；已有 include 时不重复插入，缺文件时跳过。
- LVS 命令失败时解析 `lvs.report` 头部，把 `No matching ".SUBCKT"` 等具体
  错误附到 job 的 error 信息里，不再只显示 `exit=4`。

## v0.1.15 (2026-12-05)

- 表单记忆扩展为每工艺一套: Format、Level、Threads、Cell name、Library、
  cds.lib path，全部存 `~/.pex88/config.json` 的 `form_last.<工艺>`；切换
  Technology 时恢复该工艺自己的那一套。库模式 / GDS+CDL 模式本身仍不记，
  双击历史候选的逻辑不变。
- 修复任务卡横向滚动条周期性闪烁: 滚动条改为常显 (`overflow-x: scroll`，
  4 px 轨道)；列表只在 job 结构 (状态 / 阶段 / 视图 / cell) 变化时重建，
  进度与耗时原地更新，重建时保留每个任务的 `scrollLeft`，不再跳回最左端。

## v0.1.14 (2026-12-05)

- CALIBREVIEW 的 create post-sim view 改为真实 CalibreView：`fdiBA -system OA
  -oaSchematic` 读取 RVE 网表与 PDK cellmap，在目标库写入 OA 视图 (`sch.oa`)，
  Virtuoso 可直接打开。T28 用 `icellmap.yaml_calibre`，GF22 用
  `22fdsoi_9M_2Mx_5Cx_2Ix_LBthick_calview.cellmap`。
- 修复 `Unable to find view type .../calibreview`：该报错来自把 RVE 网表当文本
  视图写入，Virtuoso 没有对应的视图类型读取器。
- T12 没有 Calibre cellmap，Format 下拉不再提供 CALIBREVIEW，只保留 DSPF /
  SPECTRE；服务端与 CLI 同样拒绝该组合。
- 前端默认视图名与后端同步：所有工艺都是
  `pex88_<format>[_<level>]_<corner>_<temp>`，Calibre 工艺不再漏掉角点。
- 任务卡第一行：状态/视图标签固定在同一行，长 cell 名单行显示、可横向滚动，
  悬停显示完整名称。

## v0.1.13 (2026-12-05)

- 页面重载后沿用上次的 Technology、Format、Level、Threads：切换时立即写入
  `~/.pex88/config.json` 的 `last_technology` 与 `form_last.<工艺>`，打开页面
  按上次的样子恢复；不记 cell 名与各种路径，双击历史候选不受影响。
- 新增 `/api/prefs`，`/api/config` 增加 `last_technology` 与 `form_last`。
- 每个工艺分别记住 Format/Level/Threads；切回该工艺时恢复它自己的那一组。

## v0.1.12 (2026-12-05)

- 新增 **Configure LVS**：表单 Corner/Threads 之后多一个按钮与 Virtual connect
  状态栏，可把 virtual connect 设为 `OFF`、`POWER_GROUND_NETS` 或 `ALL_NETS`。
- 设置随 job 进入 spec (`lvs.virtual_connect`)，同时写进用户 `~/.pex88/config.json`
  的 `lvs_last.<工艺>`，下次打开页面沿用上一次的选择。
- 四种工艺默认 `POWER_GROUND_NETS`，与 buildhost Calibre Interactive 的 runset 一致:
  T28/T12 deck 在 `VIRTUAL CONNECT COLON` 后补 `VIRTUAL CONNECT REPORT YES` 与
  `VIRTUAL CONNECT NAME "VDD" "VSS" ...`；GF45 的 `pex.lvs.cal` 补 NAME 行；
  GF22 通过 `VIRTUAL_CONNECT` 环境变量传给官方模板。LVS 与 PEX deck 同步生效。
- 网名取自任务的 POWER_GROUND_NETS；为空时回退到工艺默认 `VDD VSS`。
- View details 的 Setup 增加 Virtual connect 行 (模式与网名)。
- CLI `run` / `batch` 增加 `--lvs-virtual-connect {off,power_ground,all_nets}`；
  显式给出时同步保存为该工艺的默认。
- 修正: T28 Counter_UPDN 在 pexhost 上因两段 VDD 只有标签相连而 LVS 失败的问题，
  开启默认 virtual connect 后门级与晶体管级都能 CORRECT。

## v0.1.11 (2026-12-04)

- T12 支持 5 个 RC 角点 (`typical`、`cbest`、`cworst`、`rcbest`、`rcworst`)；
  deck 按所选角点取 `corner_root/<corner>/Tech`，非 typical 角点自动落到
  `Tech/<corner>/` 子目录。T28 仍只有 `nominal`。
- GF22 支持 5 个角点 (`nominal`、`FuncCmax`、`FuncCmin`、`FuncRCmax`、
  `FuncRCmin`)，都写进 official 模板的 `<corner>` 占位符。
- post-sim 视图名一律带角点: `pex88_<type>[_<level>]_<corner>_p<temp>C`，
  多角点并存时不会互相覆盖 (GF45 仍无 level)。
- 新增 `pex88 batch`：按 cell × corner × format × level 展开成 job 矩阵并提交到
  本机服务，支持 `--cells/--cells-file`、`--corners/--formats/--levels`、
  `--dry-run`、`--limit` (默认 64) 与 `--json`。批量只走 CLI，Web 保持单任务。
- CLI `run --corner` 与 Web `/api/run` 都按所选工艺校验角点，拼错直接拒绝。
- `/api/run` 现在保留 `lvs_filter`，CLI 提交到服务的 GF22 任务不再丢过滤器。
- T12 非 typical 角点会写出 `<cell>_CCbest|CCworst.<ext>`，后端自动改名为
  `<cell>.<ext>`，后续模板与视图步骤仍取固定文件名。

## v0.1.10 (2026-12-04)

- 步骤时间改为 `开始 → 结束 (耗时)`，从 `logs/run.log` 的阶段标记取每个阶段的
  开始时间，下一阶段开始作为结束，最后一步用 job 完成时间；GF45 与 Calibre 统一。
  步骤时间列加宽到 190 px 并禁止换行，`21:20:00 → 21:21:25 (1m 25s)` 不会折行。
- GDS/CDL 等路径缩短改为：头部保留 20 字符，尾部保留 `max - 26` 字符，中间 `...`。
- View details 的 Setup 新增 **Library path**：通过 cds.lib 解析出所选库的实际目录；
  解析失败显示 `unresolved: 原因`。

## v0.1.9 (2026-12-04)

- 任务卡规格行 (`/T28/dspf/gate/nominal/p27C`) 从 cell 名后移到 job-id 后，
  与 job-id 间隔 4 个字符；第一行只保留 cell 名与状态/视图标签，避免创建
  post-sim view 后宽度不够被截断。
- T28/T12/GF22 恢复 POWER_GROUND_NETS 输入栏；详情页 Setup 对四种工艺都显示
  已填写的电源地。
- GF22 在 Technology 下拉与 README 中的全称改为 `cmos22fdsoi`。
- Calibre 工艺的 Outputs 不再列出 `lvs.summary` (该文件只属于 GF45 StarRC 流程，
  Calibre 只产出 `lvs.report`)；GF45 仍保留。

## v0.1.8 (2026-12-04)

- 提交前严格预检 (Web 与 CLI 共用 `pex88/preflight.py`)：
  - cds.lib 必须存在且含该库的 DEFINE；
  - cell 目录、layout/schematic view 必须存在且非空；
  - 读 `<lib>/data.dm` 的 `techLibName`，必须与所选 Technology 匹配
    (GF45=`45spclo`、T28=`tsmcN28`、T12=`tsmcN12`、GF22=`cmos22fdsoi*`)；
  - 文件模式检查 GDS/CDL 存在且非空；不满足时直接拒绝建 job。
- cds.lib 输入框新增 Browse：服务器目录浏览器，可进出目录、选中文件后回填。
- View details 的 Setup 与 Outputs 两块移到步骤列表之后。
- 新增 `tests/test_preflight.py`，单测共 24 项通过。

## v0.1.7 (2026-12-04)

- 任务卡规格行改为 `cell /T28/calibre/gate/nominal/p27C`：第一段与 cell 之间留空格，
  其余段用 `/` 紧接，不再在斜杠两侧各留空格。
- View details 新增 Setup 与 Outputs 两块：
  - Setup 列出工艺、Format、Level、Corner、温度、线程、输入模式、库/view/cds.lib
    或 GDS/CDL、电源地、LVS filter、输出根与任务目录；
  - Outputs 列出 GDS、CDL、LVS 报告/汇总、提取网表，GF45 另含 star_sum、cc、
    Query 目录与 post-sim 模板；缺失项标黄显示 missing。
- 四个工艺默认提参温度统一为 27 °C；Calibre deck 现在显式写入
  `PEX EXTRACT TEMPERATURE 27`，不再依赖 Calibre 默认的 25 °C。
- post-sim 视图命名随之为 `p27C`。

## v0.1.6 (2026-12-04)

- 任务卡第一行在 cell 名后显示 `tech / format / level / corner / temp`，样式与
  job-id 一致 (Consolas 12 px、muted)，例如
  `AND / T28 / calibre / gate / nominal / p25C`。
- Calibre 三工艺 (T28/T12/GF22) 的默认温度改为 25 °C，与实际 deck 一致；
  Web 与 CLI 的 `spec.temp` 都记为 25，post-sim 视图命名随之变为 `p25C`。
- GF45 仍按作业温度 (默认 27 °C) 显示与命名。

## v0.1.5 (2026-12-04)

- 修复库模式导出 GDS 时固定使用 GF45 `45spclo.layermap` 的问题；`/api/extract` 与
  `pex88 prepare` 现在按 `--technology` / 表单 Technology 选择各自的 layer map：
  - T28: `tsmcN28/tsmcN28.layermap`
  - T12: `PDK/tsmcN12/tsmcN12.layermap`
  - GF22: `DesignEnv/VirtuosoOA/libs/cmos22fdsoi_tech_9M_2Mx_5Cx_2Ix_LB/cmos22fdsoi_tech_9M_2Mx_5Cx_2Ix_LB.layermap`
- pexhost 实测：`MyLib_stdcells/AND` 从库模式导出
  30 KB GDS + 1.8 KB CDL，0 error；导出日志确认读取 T28 layer map。
- 页面的 Extract GDS / CDL 请求体新增 `technology`，避免 T28/T12/GF22 误用 GF45 映射。

## v0.1.4 (2026-12-04)

- GF45 输出目录改为 `/work/<user>/PEX88/GF45`，四个工艺统一为
  `PEX88/GF45`、`PEX88/T28`、`PEX88/T12`、`PEX88/GF22`。
- `out_root` 仍表示基目录；作业记录仍在 `PEX88/.pex88/jobs`，不随工艺子目录变化。
- 旧 GF45 任务目录留在原处，不自动搬迁。

## v0.1.3 (2026-12-04)

- 默认输出根从 `/work/<user>/StarRC_PEX` 改为 `/work/<user>/PEX88`；
  T28/T12/GF22 仍落在 `PEX88/T28`、`PEX88/T12`、`PEX88/GF22`，GF45 直接落在 `PEX88`。
- `config.template.json`、安装脚本注释与 README 同步新默认；已存在的
  `config.json` 不受影响，仍以用户写的 `out_root` 为准。

## v0.1.2 (2026-12-04)

- 新增 create post-sim view：完成的任务可把提取结果写进 Virtuoso 库的文本视图。
  - 命名 `pex88_<viewType>[_<level>][_<corner>]_p<temp>C`；
  - GF45 保留角点、无 level：`pex88_dspf_typical_p27C`；
  - T28/T12/GF22 保留 level、无角点：`pex88_dspf_tran_p27C`、
    `pex88_spectre_gate_p27C`、`pex88_calibre_gate_p27C`；
  - 视图文件为 `design.dspf` / `netlist` / `calibreview`，各配 `master.tag`。
- 同名视图已存在时，`check-view` 返回路径、时间与大小，页面弹 warning，
  二次确认后才覆盖。
- pexhost 实测（临时库 worklib，测后已清理）：GF45 SPF 1,138,733 B 写成 DSPF 文本
  视图；T28 SPECTRE 87,559 B、CALIBREVIEW 212,435 B、T12 SPECTRE 2,644 B、
  GF22 CALIBREVIEW 8,669,980 B 均按命名落盘；重复创建返回 exists，覆盖后文件更新。
- 新增 `tests/test_views.py`（命名、三种视图文件、覆盖门槛），共 14 项单测通过。

## v0.1.1 (2026-12-04)

- T28 / T12 / GF22 的 Calibre 后端在 pexhost 上跑通，三种格式都产出可读网表：
  - T28 `202602_CDR_CKBUF_UD_ulvt_INV_x24`：DSPF 176,022 B、SPECTRE 87,559 B、
    CALIBREVIEW 212,435 B，均 status done；
  - T12 `INV_18`：DSPF 5,502 B、SPECTRE 2,644 B、CALIBREVIEW 7,668 B，均 status done；
  - GF22 `bgr`：DSPF 8,009,122 B、SPECTRE 334,558 B、CALIBREVIEW 8,669,980 B；
    DSPF 的 306 个 net、`GROUND_NET 0` 与已存参考 `bgr.spf` (8,009,460 B) 的
    net/R/C 内容一致，仅 net 顺序与 `*|DATE` 头不同。
- GF22 官方模板没有 gate 开关，界面的 Level 只保留 Transistor (后端也有显式报错)。
- T12 门级 (`LVS RECOGNIZE GATES ALL`) 单独验证：`INV_18` 的 DSPF 去掉了门内部
  `IN` 网络的 `*|P/*|I` 与 `Cg_*`，与晶体管级输出有 221 行差异。
- GF22 增加任务级 `--lvs-filter` (如 `"egncap OPEN"`)，只在用户显式给出时插入
  `LVS FILTER` 行，默认不改 PDK 模板。
- GF45 回归：`stacked_driver_test` 复用原任务输入，SPF 1,138,733 B，
  与原 PEX45 产物字节数一致，逐行只差 `*|DATE` 头；StarRC 与 post-layout 模板阶段正常。
- 修复多个 PEX88 进程 (Web + CLI) 同时写同一 job 文件时的临时文件竞争：临时名带
  pid/线程号，Windows 上遇到占用时短重试。
- 修复 CLI 只给 `--task-dir` 复用输入时被误判为缺少 `--gds/--cdl`。
- 新增 `tests/test_store.py` (并发持久化) 与 `LVS FILTER` 注入单测，共 8 项通过。

## v0.1.0 (2026-12-04)

- 抽出 `technologies.py`：四个工艺的标签、角点、Format/Level、阶段与 PDK 路径；站点可在 `config.json` 的 `technologies` 下覆盖路径。
- 任务按 `technology` 分发：GF45 仍走原 StarRC 流程，T28/T12/GF22 走新增 Calibre 后端。
- T28 xRC、T12 xACT、GF22 官方 xACT 模板接入：LVS → PHDB/PDB/FMT 或 xACT RCC。
- Format 支持 DSPF / SPECTRE / CALIBREVIEW；Level 支持 transistor，T28/T12 可切 gate（`LVS RECOGNIZE GATES ALL`）。
- pexhost deck 试验：T28 三种格式均 0 xRC error（DSPF 176 KB、SPECTRE 88 KB、CALIBREVIEW 212 KB）；T28 门级 LVS CORRECT。
- Web 与 CLI 均带 technology/format/level；非 GF45 的详情页使用通用阶段表。
- Technology 标签改为 `<简称> (<工艺库>)`。

## v0.0.0 (2026-12-04)

- 从 PEX45 v2.8.7 完整复制，包名/命令/配置目录/服务名改为 pex88。
- New job 顶部新增 Technology 选择：GF45 (45spclo)、T28 (tsmcN28)、T12 (tsmcN12)、GF22 (22FDX)，默认 GF45。
- 切换时同步角点、电源地/温度显隐、默认线程与输出根目录。
