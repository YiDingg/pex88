# 工艺与限制

PEX88 封装四个后端。下表描述随包默认值；工艺已是数据文件 (`config/technologies/*.yaml`，站点覆盖放 `/opt/pex88/site/technologies/`)，复用现有后端的新 PDK 只需一份 profile，不用改代码。

## 1. 能力矩阵

| 工艺 | 后端 | 格式 | Level | 角点 | 默认线程 |
|---|---|---|---|---|---|
| GF45 (45spclo) | StarRC | DSPF | transistor | nominal、FuncCmax、FuncCmin、FuncRCmax、FuncRCmin、SigCmax、SigCmin | 8 |
| T28 (tsmcN28) | Calibre xRC | DSPF、SPECTRE、CALIBREVIEW | transistor、gate | nominal | 16 |
| T12 (tsmcN12) | Calibre xACT | DSPF、SPECTRE、CALIBREVIEW | transistor、gate | typical、cbest、cworst、rcbest、rcworst | 16 |
| GF22 (cmos22fdsoi) | Calibre xACT | DSPF、SPECTRE、CALIBREVIEW | transistor | nominal、FuncCmax、FuncCmin、FuncRCmax、FuncRCmin | 8 |

默认 level: T28 与 T12 为 **gate** (xcell 清单里的器件保持黑盒；`--level transistor`
仍可做完整晶体管级抽取)；GF45 与 GF22 只有一级 `transistor`。四者默认 27 °C，均接受 `--temp`。

## 2. 阶段

| 工艺 | 阶段 |
|---|---|
| GF45 | prepare → LVS → query → StarRC → template |
| T28 | prepare → LVS → PHDB → PDB → format |
| T12 | prepare → LVS → PHDB → extract |
| GF22 | prepare → configure → LVS → extract |

## 3. 输出扩展名

| 格式 | 扩展名 |
|---|---|
| DSPF | `.dspf` |
| SPECTRE | `.spectre` (伴生 `.spectre.pex`、`.pxi`) |
| CALIBREVIEW | `.calibreview` |
| HSPICE (支持时) | `pex.netlist` |

GF45 的 StarRC 输出用 `.spf`；查看器同时接受 DSPF 与 SPF。

## 4. 限制与差异

- **T12 的 CALIBREVIEW** 使用 PDK 自带的完整 iCellmap
  `PDK/iDeck/RCX/icellmap.yaml` (166 个器件模型)；`iPDK_Patch_.../update_item/icellmap.yaml`
  是同一份映射的较小子集。
  v0.9.9 起视图还包含提取出的寄生 R/C；更早版本生成的视图需要重建。
- **GF22 只支持晶体管级**: deck 没有 gate 识别开关。
- **GF45 只支持 DSPF**，没有 Calibre LVS/PHDB 阶段，走 StarRC。
- **T28 只有一个角点** (`nominal`)；T12 非 typical 角点的 tech 文件在 `<corner>/Tech/<corner>/`，Calibre 可能写 `_CCbest` / `_CCworst` 后缀，PEX88 会改名为 `<cell>.<ext>`。
- **温度**改变 deck 的提取温度，不是仿真温度。
- **不排除电源网、节点名取源名**: 派生的 T12/T28/GF22 deck 会注释掉
  `PEX EXTRACT EXCLUDE` (电源网照常提取，保留电源上的去耦与 MOM 寄生)，并以
  `PEX NETLIST ... SOURCENAMES` 写出，网表节点名跟随 CDL/源名；PDK 原文件不改。

## 5. 后端风味与 deck 模板

`backend` 选择 Python 模块；模块内部走哪条流程由两个字段决定：

| 字段 | 取值 | 含义 |
|---|---|---|
| `backend_flavor` | `tsmc`、`gf22`、`starrc` | Calibre TSMC 包装、GF22 xACT 模板或 StarRC 流程 |
| `deck_family` | `t28`、`t12`、`gf22` | PDK 家族，用于 DFM/rules 与 `-xrc` / `-xact` |
| `decks` | `{lvs: <路径>, star: <路径>}` | 可选 deck 模板，相对 `config/technologies/` |

模板只支持 `${name}` 占位符，缺占位符会直接报错；profile 没有 `decks`
时回退到内置 Python deck。`pex88 config check` 会校验这些字段的类型。

旧的 GF45 平铺键 (`pdk_home`、`lvs_deck`、`techdir_lvs` 等) 不再自动迁移。
配置里若还带着它们，只打一条告警并忽略——GF45 路径唯一来源是工艺 profile。
需要改路径请写进 `technologies.gf45.settings`。

## 6. PDK 路径

deck、corner root 与 layer map 在工艺配置里，不在本页。改 PDK 路径属于配置变更：

```bash
pex88 config paths
pex88 config show --tech t28
pex88 config check --deep
```

`config check` 在任务运行前校验 profile 结构、必需文件、工具命令与版本。主机 profile 见维护者的 [管理与部署](admin.md)。
