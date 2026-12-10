# 任务目录与产物

每个任务独占一个任务目录。请保留它：里面是输入、生成的 deck、日志，以及解释和复现结果所需的全部产物。

## 1. 位置与命名

```text
<out_root>/<YYYYMMDD-HHMMSS>-<serial>_<cell>/
```

`out_root` 默认 `/work/<user>/PEX88`，下面按工艺分 `GF45`、`T28`、`T12`、`GF22`。任务记录在 `<out_root>/.pex88/jobs/<job_id>/job.json`，不在任务目录内。

## 2. v2 布局 (全工艺; T28/T12 自 v0.6.32, GF45/GF22 自 v0.6.36)

```text
<job>/
├── in/          <cell>.gds、<cell>.cdl
├── pdk/         rules*、*.ptf、*.mipt、source.added、xcell、*mapping
├── decks/       lvs.deck、pex.deck; GF45: pex.lvs.cal、star.cmd、query.cmd
├── lvs/         lvs.report、lvs.report.ext、calibre_erc.*、运行中的 svdb/;
│                GF45: <cell>.lvs.report、lvs.summary、query_output_StarRC/
├── out/         <cell>.dspf / .spectre / .calibreview;
│                GF45: <cell>.spf、.cc、.star_sum、.spice、postsim.scs
├── reduction/   plan_<hash>.json.gz、reduced.dspf、reduction.csv、mapping.csv
├── logs/        成功后为 run.log.gz; env.sh
└── DFM -> PDK   仅 T12
```

`decks/` 是否存在是 v2 布局的标记。T12 的 `DFM` 必须留在任务根目录，因为 `dfm_device` 按运行目录解析 `./DFM/variable_file`。

## 3. 旧布局

没有 `decks/` 标记的旧任务仍使用旧版扁平布局：

```text
in/ logs/ sim/ svdb/ rules* DFM/ source.added xcell ...
lvs.deck pex.deck lvs.report <cell>.dspf
```

PEX88 同时识别两套布局；不要手工搬文件，除非同步修改任务记录。

## 4. 文件说明

| 路径 | 含义 |
|---|---|
| `in/<cell>.gds`、`.cdl` | LVS/PEX 使用的输入 |
| `decks/lvs.deck`、`pex.deck` | 已写入路径、角点与温度的任务专用 deck |
| `pdk/rules` | 指向 PDK 规则文件的软链 (T12 为小的重写副本) |
| `lvs/lvs.report` | Calibre LVS 对比报告 |
| `out/<cell>.dspf` | 提取出的寄生网表 |
| `reduction/` | RC plan 与降阶网表 |
| `logs/run.log.gz` | 成功任务的完整工具日志 |
| `lvs/svdb` | Calibre LVS 数据库；成功后删除 |

## 5. 成功任务的清理

Calibre 工艺 (T28/T12/GF22) 成功后会：

- 删除 `lvs/svdb` (T28 约 150 MB)；
- 把 `logs/run.log` 压成 `run.log.gz`；
- 删除空的 `sim/`；
- 删除 `.dspf2oa*` 临时目录。

失败任务保留 svdb 与明文日志供排错。View details 的 svdb 行显示 `auto-deleted`。

## 6. 复制与复用

- 要换设置重跑，提交新任务并用 `--task-dir` 指向旧任务；PEX88 只把它当 GDS/CDL 来源，不当作输出目录。
- 不要在同一个任务目录里并发跑两个任务：Calibre 会写 `svdb/`，并发会互相破坏。
- 读别人账号的任务时，读其 `job.json` 与任务目录；写操作需要对目录有权限。

## 7. 任务记录字段

`<out_root>/.pex88/jobs/<job_id>/job.json` 的 `outputs` 保存解析后的结果：

| 字段 | 含义 |
|---|---|
| `netlist` / `format` / `level` | 产物路径与请求的设置 |
| `report` | 生成了 LVS 报告时的路径 |
| `extraction_mode` | Calibre 的 `PEX EXTRACTION MODE` 行，例如 `GATE-LEVEL` 或 `FLAT-(TRANSISTOR LEVEL)` |
| `warnings` | 可读警告，包括 xcell 重复抽取提示 |
| `xcell_hits` / `xcell_ack` | T28/T12 晶体管级任务命中的器件，以及用户是否仍选择继续 |

View details 会显示提取模式与命中的 xcell 器件，便于事后判断网表是否带翻倍偏差。
