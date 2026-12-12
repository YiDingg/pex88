# RC 降阶

RC 降阶把大的提取 DSPF 变成更小、仿真更快的网络。PEX88 不跑仿真；它只生成降阶网表，并可选地创建 OA 视图。

## 1. 选项

| 选项 | 默认 | 含义 |
|---|---|---|
| 算法 | `auto` | `auto`、`star`、`tree`、`kstar`、`ticer_sparse`、`ticer` |
| 地网 | `rc` | `rc` Keep RC、`rc_sparse` Simplify R、`ideal` Ideal ground |
| 精度预设 | `moderate` | `conservative` / `moderate` / `liberal`，见 §1.1 |
| Top K CC | 20 | 每个 victim 网保留的耦合伙伴数；弱耦合伙伴贡献了大部分串扰误差 |
| Max nodes | 600 | 精确降阶节点上限；更大的网走 TICER |
| Max R error | 随预设 | star/tree/k-star 拟合 R 误差超过该比例的网跳过；显式值覆盖预设门槛 |
| Processes | Auto | 按网降阶的进程数；Auto = min(8, 核数, 网数/8)，上限由 `plan_processes` 控制 |

### 1.1 精度预设

| 预设 | star/tree 门槛 | 负电阻网 | TICER 剪边 | GF22 bgr.dspf |
|---|---:|---|---|---:|
| `conservative` | 5 % | 保留，整网跳过 | 关 | 3.20 MB，AC 4.1 % |
| `moderate` (默认) | 25 % | 带符号 TICER | 6 度 | 0.80 MB，AC 4.7 % |
| `liberal` | 50 % | 丢弃 (warning) | 6 度 | 0.80 MB，AC 4.7 % |

`moderate` 对含负电阻的网做带符号导纳的 Kron 消元：终端 DC 矩阵保持不变，
消元后仍为负的电阻原样写回，因此这类网不再整网保留。耦合伙伴默认保留 20 个：
GF22 bgr.dspf 上只留 3 个时 AC 误差 16.4 %，留 20 个为 4.7 %，代价约 60 kB。
`liberal` 先丢弃负电阻，最终网表与 moderate 几乎相同，只作为告警后继续的模式。
非默认预设会写进 plan warning，并进入默认视图名
(`pex88_schrc_c_...` / `pex88_schrc_l_...`)。

`auto` 按引脚数选择，树模型误差超过 50 % 时回退 TICER sparse。大网按低度数优先消元，消元顺序用惰性堆维护，10k 节点的电源网格不到 1 s。

## 2. Web 操作

1. 在已完成的 DSPF/SPF 任务上打开 **Generate schematic with RC**。
2. 点击 **Generate plan**。关闭对话框不会终止后台。
3. 查看 plan：处理/跳过网数、Cg、CC 对、pin R、星形拟合误差、源 → 降阶的 node/R/C/RC。
4. 需要时改选项再生成。
5. 点击 **Generate schematic with RC** 写降阶网表与 OA 视图。

**View plans** 列出该任务的全部缓存 plan，并显示 PEX88 版本、角点/温度、plan 缓存大小 (`Plan`) 与
该 plan 写出的降阶网表 (`Netlist`)；
**Details** 打开完整元数据 (DSPF 哈希、耗时、worker 数、耦合覆盖率、
预化简统计与跳过原因)。**Apply** 回填其设置，**Delete** 确认后删缓存。已经生成过视图的 plan 显示绿色 **done**，悬停可看视图名与时间；状态记在 `<task>/reduction/applied.json`，删除 plan 缓存时一并清除。

## 3. plan 缓存

每个任务/选项组合缓存为：

```text
<task>/reduction/plan_<hash>.json.gz
```

缓存记录创建时间、耗时、totals 与源大小。Web 重启后复用；DSPF 或选项变化会重建。默认 **Generate schrc plan with default setup** (Auto / Keep RC / K=3 / 600 nodes / 25 %) 会在 DSPF 任务后自动运行。

## 4. 产物

`<task>/reduction/` 下：

| 文件 | 内容 |
|---|---|
| `reduced.dspf` | 降阶网表，器件段不变，未降阶的网保留 |
| `reduction.json` | 完整 plan、选项与逐网细节 |
| `reduction.csv` | 每网一行 |
| `mapping.csv` | 源 → 降阶节点映射 |

`rc-view` 额外写 `design.dspf` 与 OA DSPF 视图。降阶视图是完整网表，可直接在 ADE 实例化。

## 5. 精度与限制

- 降阶视图的 tCQ 比全量后仿**乐观约 3–17 %**；用于迭代与相对比较。
- 签核用全量提取 DSPF，不用降阶视图。
- 星形拟合 R 误差超过门限的网被跳过，在降阶 DSPF 中保持原样。
- INV 量级的 cell 可能没有时间收益，因为仿真器固定启动开销占主导。
- 实测设置对比见 [RC 设置](rc-setup.md)。

## 6. 命令行

```bash
pex88 reduce <job_id> --kcc 20 --max-nodes 600 --processes 0   # 0 = 自动
pex88 rc-view <job_id> --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
pex88 rc-view-batch --jobs id1,id2 --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
```

`reduce` 只写降阶产物；`rc-view` 额外创建 OA 视图。
