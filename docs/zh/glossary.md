# 术语表

| 术语 | 在 PEX88 中的含义 |
|---|---|
| **PEX** | 寄生提取：从版图导出 R/C，生成后仿网表 |
| **LVS** | 版图与原理图对比；PEX88 要求 LVS 正确后才提参 |
| **DSPF** | 详细标准寄生格式；RC 查看与降阶的主要输出 |
| **SPF** | StarRC 使用的标准寄生格式；GF45 的默认输出 |
| **CDL** | 从原理图导出的电路网表；LVS 的 source |
| **GDS** | 版图 stream 文件；LVS 的 layout 输入 |
| **PHDB** | Calibre xRC/xACT 在器件提取前建立的寄生层次库 |
| **PDB** | T28 xRC 在格式化前使用的寄生数据库步骤 |
| **xRC** | Calibre 规则式 RC 提取流程 (`calibre -xrc`)，T28 使用 |
| **xACT** | Calibre 提取引擎/流程 (`calibre -xact`)，T12/GF22 使用 |
| **StarRC** | GF45 使用的 Synopsys 提取工具 |
| **svdb** | Calibre LVS 数据库；运行期使用，成功后删除 |
| **Cg** | 一个网对地的电容 |
| **CC** | 两个网之间的耦合电容 |
| **KCC / K** | 每个 victim 网保留的最强耦合伙伴数 |
| **RC** | 路径电阻 × 总电容；一阶延迟代理，不是 SPICE 延迟 |
| **schrc** | PEX88 的降阶/反标原理图视图族 |
| **TICER** | 通过消去内部 RC 节点做模型降阶的算法 |
| **star / tree / k-star** | RC 网络合成拓扑；`auto` 按引脚数与拟合误差选择 |
| **plan** | 一个任务 + 一组选项的降阶结果缓存 |
| **post-sim view** | 从提取 DSPF 创建的 OA 视图，供 ADE/Spectre 使用 |
| **dspf2oa** | 把 DSPF 转成 OA DSPF 视图的工具 |
| **accepted / skipped net** | 网被降阶，或因星形拟合 R 误差超过门限被跳过 |
| **job** | 一次提参运行，拥有独立任务目录 |
| **corner** | 工艺/RC 角，例如 `typical`、`rcworst`、`nominal` |
| **technology** | `gf45`、`t28`、`t12`、`gf22` 之一 |
