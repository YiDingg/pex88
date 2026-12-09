# RC 设置对比 (T28 INV_x2 与 Counter 8bit)

反标降阶用精度换规模。本页用两个 T28 门级任务 (INV_x2 与 8bit Counter_UPDN_synRst_EN)
定量给出 **Generate schematic with RC** 里 `Algorithm` / `Ground net` / `K CC`
各组合的精度代价。

结论先说: 地网是主因, 算法影响很小, 耦合上限 K 对延时的影响更小;
所有反标视图都比全量 DSPF 乐观, 签核数字仍要用全量视图。

## 1. 三个设置各改什么

降阶把每个 net 的内部 RC 网络替换为 1 个集中电容、Top-K 跨网耦合电容与 pin 串联电阻。

| 设置 | 取值 | 改变的部分 |
|---|---|---|
| Algorithm | auto / star / tree / k-star / TICER sparse | 引脚间电阻网络的合成方式 |
| Ground net | Keep RC / Simplify R / Ideal ground | 电源地网络是否保留、如何化简 |
| K CC | 0 / 1 / 3 / 5 | 每个 victim net 保留的耦合电容数 |

`Auto` 按引脚数逐 net 选择: ≤8 引脚星形, 9–32 引脚 TICER sparse, >32 引脚树模型,
树模型误差超过 50 % 时回退 TICER sparse; 其余选项强制所有 net 用同一种模型。

## 2. 仿真口径

| 项目 | 取值 |
|---|---|
| 工艺 | TSMC 28 nm, gate level, nominal, 27 °C, TT |
| 电源 | 1.0 V |
| 输入边沿 | 5 ps, 50 % 阈值 |
| INV_x2 负载 | 4 fF, 输入周期 2 ns |
| Counter 负载 | 无, 时钟周期 2 ns (500 MHz), EN=1, UP=1, RST=0 |
| 基线 | 展平 CDL (前仿) 与全量 `pex88_dspf_gate_nominal_p27C` 视图 |
| 矩阵 | 5 算法 x 3 地网 x K = 0/1/3/5, 每个 cell 60 个视图 |
| 仿真器 | Spectre 25.1, `tran` maxstep 1 ps, errpreset moderate |

每个反标视图都用它自己的 `design.dspf` 经 `dspf_include` 仿真, 与 ADE 实例化所用文件一致。
前仿网表是 auCdl CDL 展平到晶体管; 后仿基线是 Calibre 全量 DSPF。
能量按一个时钟周期 (Counter) 或一个输入周期 (INV) 对 VDD 电流积分。

## 3. 基线

![基线对比](/docs/assets/fig6_baselines.png)

图 1. 前仿、全量后仿与 60 个反标视图的最优/最差对比。INV_x2 用延时 (ps) 与单周期能量 (fJ), Counter 用 tCQ (ps) 与单周期能量 (pJ)。

| 指标 | CDL 前仿 | 全量后仿 | 60 个反标视图 | 反标均值 |
|---|---|---|---|---|
| INV_x2 tpd (ps) | 7.31 | 9.20 | 8.86 – 9.31 | 9.13 |
| INV_x2 能量 (fJ) | 4.99 | 5.29 | 5.28 – 5.30 | 5.29 |
| Counter tCQ (ps) | 9.71 | 21.65 | 17.98 – 21.06 | 19.67 |
| Counter 能量 (pJ) | 6.71 | 6.09 | 5.94 – 6.38 | 6.14 |
| Counter Fmax (GHz, 62.5 ps 网格) | >= 20 | 16 | 全部 16 | 16 |
| Counter Fmax (GHz, 1 ps 细扫, 4 个 case) | >= 20 | 18.18 | 17.54 - 18.52 | 18.52 |

寄生让 Counter 的 tCQ 增加 123 %, INV 增加 26 %。反标视图保留了主要退化,
但整体比全量后仿乐观 3 – 17 %。Counter 后仿能量低于前仿, 因为边沿变慢、短路电流下降;
INV 相反 (+6 %), 因为 4 fF 负载项占主导。

## 4. Counter: 延时与能量

![Counter tCQ](/docs/assets/fig1_counter_tcq.png)

图 2. Counter tCQ (ps) 随算法、地网与 K 的变化。每格为一次独立仿真; 全量后仿基线 21.65 ps, CDL 前仿 9.71 ps。

| 算法 / 地网 | K=0 | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| auto / rc | 20.06 | 20.06 | 20.79 | 20.37 |
| auto / rc_sparse | 20.31 | 20.31 | 21.06 | 20.64 |
| auto / ideal | 18.63 | 18.63 | 19.25 | 18.85 |
| star / rc | 19.79 | 19.79 | 20.36 | 19.92 |
| star / rc_sparse | 20.05 | 20.05 | 20.64 | 20.19 |
| star / ideal | 18.34 | 18.34 | 18.79 | 18.36 |
| tree / rc | 19.19 | 19.19 | 20.07 | 20.04 |
| tree / rc_sparse | 19.42 | 19.42 | 20.31 | 20.28 |
| tree / ideal | 17.98 | 17.98 | 18.79 | 18.75 |
| kstar / rc | 19.72 | 19.72 | 20.56 | 20.48 |
| kstar / rc_sparse | 19.95 | 19.95 | 20.81 | 20.73 |
| kstar / ideal | 18.45 | 18.45 | 19.24 | 19.15 |
| ticer_sparse / rc | 19.95 | 19.95 | 20.76 | 20.35 |
| ticer_sparse / rc_sparse | 20.21 | 20.21 | 21.03 | 20.62 |
| ticer_sparse / ideal | 18.52 | 18.52 | 19.22 | 18.83 |

![Counter 能量](/docs/assets/fig2_counter_energy.png)

图 3. Counter 单周期能量 (pJ) 在同一矩阵下的取值。

| 算法 / 地网 | K=0 | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| auto / rc | 6.097 | 6.097 | 6.065 | 6.062 |
| auto / rc_sparse | 5.972 | 5.972 | 5.940 | 5.937 |
| auto / ideal | 6.318 | 6.318 | 6.285 | 6.282 |
| star / rc | 6.125 | 6.125 | 6.112 | 6.111 |
| star / rc_sparse | 6.000 | 6.000 | 5.985 | 5.984 |
| star / ideal | 6.347 | 6.347 | 6.330 | 6.328 |
| tree / rc | 6.117 | 6.117 | 6.081 | 6.078 |
| tree / rc_sparse | 5.992 | 5.992 | 5.957 | 5.953 |
| tree / ideal | 6.337 | 6.337 | 6.300 | 6.297 |
| kstar / rc | 6.158 | 6.158 | 6.144 | 6.142 |
| kstar / rc_sparse | 6.031 | 6.031 | 6.016 | 6.013 |
| kstar / ideal | 6.382 | 6.382 | 6.363 | 6.362 |
| ticer_sparse / rc | 6.115 | 6.115 | 6.078 | 6.073 |
| ticer_sparse / rc_sparse | 5.990 | 5.990 | 5.953 | 5.948 |
| ticer_sparse / ideal | 6.336 | 6.336 | 6.298 | 6.293 |

三点观察:

- **地网是第一主因。** 按算法与 K 平均, ideal 18.65 ps, keep-RC 20.05 ps,
  simplify-R 20.31 ps, 跨度 7 – 8 %, 大于其他因素之和。
- **算法最多影响 3 %。** tree 最快 (均值 19.29 ps), auto 最慢 (19.91 ps, 保留的电阻略多),
  star / k-star / TICER sparse 居中。
- **K 对延时影响很小。** K=3 比 K=0/1 慢 2 – 3 % (多出的耦合电容加载了 net),
  K=5 与 K=3 相差 1 % 以内。能量方向相反: 地网电阻越大平均电流越小,
  rc_sparse 组能量最低 (5.94 – 6.00 pJ)。

## 5. Counter: 最大时钟频率

![Counter Fmax](/docs/assets/fig5_counter_fmax.png)

图 4. Counter 最大时钟频率的粗扫 (2 ns 到 50 ps, 62.5 ps 网格)。CDL 前仿在 50 ps 周期仍能正确二分频 (≥20 GHz, 扫描上限); 全量后仿与全部 60 个反标视图在 62.5 ps 通过、50 ps 失败 (16 GHz)。

![Counter Fmax 细扫](/docs/assets/fig9_fmax_fine.png)

图 5. 4 个代表 case 在 1 ps 细扫 (50、52 – 62、62.5 ps) 下的 Counter Fmax。虚线为全量 DSPF 基线。

62.5 ps 粗网格把所有 case 都压成 16 GHz, 但频率上限并非不变。1 ps 细扫给出:
全量 DSPF 18.18 GHz (55 ps), `auto + rc + K=3` 与 `tree + ideal + K=0` 都是
18.52 GHz (54 ps), `ticer_sparse + rc_sparse + K=0` 只有 17.54 GHz (57 ps)。
四个 case 跨度 0.98 GHz (5.6 %): 两个快设置比全量高 1.9 %, 最慢的低 3.5 %。
Fmax 区分设置的能力比 tCQ 弱, 但并非不敏感; 1 ps 步长足以看出差异。

## 6. INV_x2

![INV 延时](/docs/assets/fig3_inv_delay.png)

图 6.  INV_x2 传播延时 (ps)。只有 3 个 net, 降阶几乎无空间, 60 个视图全部落在 0.45 ps 内。

| 算法 / 地网 | K=0 | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| auto / rc | 9.20 | 9.20 | 9.20 | 9.20 |
| auto / rc_sparse | 9.19 | 9.19 | 9.20 | 9.20 |
| auto / ideal | 8.91 | 8.91 | 8.91 | 8.91 |
| star / rc | 9.20 | 9.20 | 9.20 | 9.20 |
| star / rc_sparse | 9.19 | 9.19 | 9.20 | 9.20 |
| star / ideal | 8.91 | 8.91 | 8.91 | 8.91 |
| tree / rc | 9.31 | 9.31 | 9.31 | 9.31 |
| tree / rc_sparse | 9.30 | 9.30 | 9.31 | 9.31 |
| tree / ideal | 9.02 | 9.02 | 9.02 | 9.02 |
| kstar / rc | 9.14 | 9.14 | 9.14 | 9.14 |
| kstar / rc_sparse | 9.14 | 9.14 | 9.14 | 9.14 |
| kstar / ideal | 8.86 | 8.86 | 8.86 | 8.86 |
| ticer_sparse / rc | 9.27 | 9.27 | 9.27 | 9.27 |
| ticer_sparse / rc_sparse | 9.27 | 9.27 | 9.27 | 9.27 |
| ticer_sparse / ideal | 8.99 | 8.99 | 8.99 | 8.99 |

![INV 能量](/docs/assets/fig4_inv_energy.png)

图 7.  INV_x2 单周期能量 (fJ)。色标跨度只有 0.02 fJ, 属于数值噪声, 能量与设置无关。

K 对反相器完全没有影响 (只有一对 net, 耦合低于门限), 算法只带来 0.45 ps 的差别;
地网仍是主因, ideal 比 keep-RC 快 0.3 ps。

## 7. 拓扑与延时

![拓扑散点](/docs/assets/fig7_topology_scatter.png)

图 8.  Counter tCQ 与视图内降阶电阻数的关系, 颜色为算法。ideal 组集中在左下角, 但同样 R 量级下 tCQ 仍分散约 1 ps。

散点说明总电阻数不是好指标: 关键 tCQ 路径只经过少数几个 net, 起作用的是那条路径上的电阻,
而不是全局器件数。`Ideal ground` 占优, 是因为它移除了压在时钟与输出路径上的 VSS 网络。

## 8. 仿真代价

反标视图的目的就是在接近后仿精度的同时降低仿真代价。下表取自每次仿真 Spectre 自己报告的
`Time used: CPU / elapsed` 与 `Peak memory`, 以及网表和 PSF 波形的体积。

![仿真代价](/docs/assets/fig8_sim_cost.png)

图 9.  Counter 的仿真代价。左: 各设置的平均墙钟时间与相对全量后仿的加速比; 右: 60 个反标视图的墙钟时间与网表体积, 颜色为地网。

| Counter, 2 ns 时钟, 12 ns 瞬态 | CDL 前仿 | 全量后仿 | 60 个反标视图 | 反标均值 |
|---|---|---|---|---|
| 墙钟时间 (s) | 15.8 | 59.5 | 28.0 – 50.3 | 34.3 |
| 相对全量后仿 | 3.77x | 1.00x | 1.18 – 2.12x | 1.73x |
| 峰值内存 (MB) | 432 | 773 | 561 – 657 | 601 |
| 网表体积 (MB) | 0.06 | 5.0 | 2.5 – 4.7 | 3.2 |
| PSF 波形 (MB) | 9.4 | 930 | 170 – 185 | 177 |

- **加速 1.2 – 2.1x, 平均 1.7x。** 最快 `kstar + ideal + K=0` (28.0 s), 最慢
  `ticer_sparse + rc + K=0` (50.3 s); 地网决定时间: ideal 平均 30.7 s,
  rc_sparse 33.0 s, rc 36.1 s。
- **波形体积缩小约 5 倍。** 一次 12 ns 瞬态全量后仿写 930 MB PSF, 反标视图只有 170 – 185 MB,
  对扫参与归档的收益比墙钟时间更明显。
- **峰值内存降 22 %** (773 → 601 MB), 网表从 5.0 MB 降到 2.5 – 4.7 MB。
- 以上是 8 路并行批次中 Spectre 的自报值; 串行复测全量后仿 59.5 s、`kstar/ideal/k0` 28.3 s、
  `ticer_sparse/rc/k0` 49.9 s, 与并行值一致, 计时未被排队污染。
- **INV_x2 没有时间收益**: 全量后仿 10.2 s, 反标 10.0 – 10.3 s。该规模下约 10 s 是固定的
  启动与解析开销, 降阶只在 net 数多的单元上有意义。

## 9. 推荐设置

| 目的 | 设置 | Counter tCQ | 仿真时间 |
|---|---|---|---|
| 日常迭代 | auto + rc + K=3 | 20.79 ps (比全量后仿低 4 %) | 42.2 s |
| 乐观边界 | tree + ideal + K=0 | 17.98 ps | 28.6 s |
| 保守边界 | ticer_sparse + rc_sparse + K=3 | 21.03 ps | 35.6 s |
| 最快扫描 | kstar + ideal + K=0 | 18.45 ps | 28.0 s |
| 耦合研究 | 固定算法, 扫 K = 0/1/3/5 | — | — |

经验规则:

1. 用 `tree + ideal` 作快包络、`ticer_sparse + rc_sparse` 作慢包络; 反标用于时序判断时两者都报。
2. 默认 K=3 即可; 提到 5 不改变延时, 只多电容与仿真时间。
3. 反标视图不能用于签核: 它一律比全量 DSPF 快, INV 差 3 %, Counter 最多差 17 %。
4. 签核 Fmax 用全量 DSPF 加 1 ps 步长扫描。1 ps 分辨率下反标设置之间最多差 5.6 %;
   12.5 ps 或更粗的网格会把这个差异抹平。
5. 批量扫参用 `kstar + ideal` 或 `tree + ideal`: 运行时间约为全量后仿的一半、波形约 1/5,
   延时仍在快/慢包络内; 需要正式对比数字时用 `auto + rc + K=3`, 它最接近全量后仿, 但只有 1.4x 加速。

## 10. 复现

```bash
# 生成一个视图
pex88 rc-view <job_id> --lib <lib> --cell <cell> --cdslib <cds.lib> \
  --algorithm tree --ground-mode ideal --kcc 0

# 查看视图是用什么设置生成的
cat <lib>/<cell>/<view>/pex88_info.json
```

完整矩阵、仿真 deck、PSF 波形与 CSV 汇总归档在任务输出目录
`output/20261207-0935_PEX88_反标算法对比_T28_INV与Counter/`
(`sim_results.csv`、`fmax_counter.csv`、`fmax_counter_fine.csv`、
`fmax_summary.csv`、`view_stats.csv`)。1 ps 细扫脚本为 `tools/fmax_fine.py`。

## 11. 局限

- 只跑了一个角点 (TT, 1.0 V, 27 °C), 没有 SS/FF 或电压外推。
- Counter 输出无负载; 带真实扇出后绝对值会变化。
- 前仿基线用展平的 auCdl CDL, 器件参数一致, 但连线按定义为理想。
- Fmax 判据是 Q0 周期等于两倍时钟周期。粗扫从 2 ns 到 50 ps、网格 62.5 ps;
  1 ps 细扫 (50、52 – 62、62.5 ps) 只覆盖 4 个代表 case, 其余 56 个视图最好也只有 16 GHz 分辨率。
