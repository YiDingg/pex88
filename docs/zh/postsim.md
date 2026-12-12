# 后仿视图

后仿视图把提取网表变成 ADE 可实例化的对象。视图写进目标 Virtuoso 库；任务目录保留源 DSPF 与日志。

## 1. 支持的视图类型

| 格式 | 视图内容 | ADE 可用 |
|---|---|---|
| DSPF | `layout.oa` (OA DSPF)、`data.dm`、`design.dspf` | 是 |
| SPECTRE | `netlist.oa`、`spectre.scs`、`netlist`、`.spectre.pex`、`.pxi` | 是，用 Spectre 视图 |
| CALIBREVIEW | 通过 `fdiBA` 写真实 CalibreView 原理图 | T28 / T12 / GF22 |

T12 使用 PDK 自带的完整 iCellmap `PDK/iDeck/RCX/icellmap.yaml`。
v0.9.9 起生成的视图还包含提取出的寄生 R/C；更早版本生成的视图需要重建。

## 2. 命名

完整提取视图默认：

```text
pex88_<format>_<level>_<corner>_p<temp>C
```

GF45 的 format 段包含 `tran`，例如 `pex88_dspf_tran_nominal_p27C`。

降阶/反标原理图使用：

```text
pex88_schrc_<alg>_<gnd>_k<KCC>_<format>_<level>_<corner>_p<temp>C
```

所有标签即使取默认值也会写出。算法代码：`a` auto、`s` star、`t` tree、`k` k-star、`x` TICER sparse；地网代码：`rc`、`rs` Simplify R、`id` Ideal ground。

## 3. 端口顺序

ADE 按位置连接实例。PEX88 读取 CDL `.SUBCKT` 的端口顺序，在调用 `dspf2oa` 前把 DSPF 顶层 `.subckt` 重排成同样顺序。端口集合不一致时拒绝创建并列出 `missing` / `extra`；应修 CDL 或提取，不要改视图引脚名。

## 4. 创建视图

在 Web 页面打开已完成的 DSPF 任务，点击 **Create post-view** (或在 View details 里点 **Create post-sim view**)。降阶视图用 **Generate schematic with RC** 及其 **Open** 按钮。

对话框在确认前不会创建任何东西。目标视图已存在时，PEX88 显示逐字段对比，并要求点击 **Overwrite**。**All corners of this cell** 按不同角点与温度各创建一个视图，复用目标库。文件模式任务没有库信息，需在对话框中填写 Library、Cell 与 cds.lib 路径。

命令行等价：

```bash
pex88 rc-view <job_id> --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
pex88 rc-view-batch --jobs id1,id2 --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
```

## 5. 使用视图

- 在 ADE 里实例化视图；不要把原始 `.dspf` 文件当成原理图绑定。
- DSPF 视图包含完整器件段与所有未降阶的网；不需要 Schematic Check and Save 即可仿真。
- 视图内的 `design.dspf` 是保留的文本源；Spectre 仍可用 `dspf_include` 读取。
- `pex88_info.json` 记录源任务、选项与文件列表；覆盖对话框会比较这些字段。

## 6. 常见错误

| 信息 | 含义 | 处理 |
|---|---|---|
| `SFE-868` | `.spectre.pex` 或 `.pxi` 缺失 | 用 v0.2.2+ 重建 |
| `SFE-45` | 实例绑定到文件，不是视图 | 绑定 `pex88_*` 视图 |
| `DSPF .subckt spans multiple lines` | 旧解析器 | 用 v0.5.6+ |
| 端口不一致 | CDL 与 DSPF 端口集合不同 | 修 CDL/提取后重建 |
