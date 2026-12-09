# 寄生查看器

已完成的 DSPF/SPF 任务会出现 **View RC results** 按钮。查看器是只读的：只解析提取网表，不修改任务。

## 1. 可用条件

任务完成且输出为 DSPF/SPF 时按钮出现。当前流程里 SPECTRE 与 CALIBREVIEW 任务不保留 DSPF 旁路文件；需要查看器时用 Format = DSPF 重跑。

## 2. 总览

总览显示总电容与耦合电容、R/C 元件数、Top net 与 C–R 散点。耦合百分比是网间耦合占总电容的比例；数值很高而地电容几乎为 0 时，通常是把衬底/公共网当成了耦合伙伴。

## 3. 网络与耦合

- 网络表可搜索、排序，并导出 CSV。
- 耦合对列出最强的 victim/aggressor 对。
- 耦合矩阵把 Top net 画成完整 N×N 网格 (Top 12)。
- 点击某行打开单网抽屉：C 拆分、R 路径、耦合伙伴、RC 拓扑与两端电阻读数。

## 4. RC 拓扑

拓扑视图绘制单个网的提取网络。工具栏有 **Layout** 与 **Fit**：

- **Layout** 以 15 % 透明度叠加任务 GDS 的关键层 (OD、PO、CO、M*、VIA*)，与 DSPF 节点坐标对齐。
- **Fit** 恢复初始缩放；滚轮以鼠标位置为中心缩放。
- **Open window** 在独立浏览器窗口打开完整网络面板。

节点数超过 300 的网，抽屉只保留端子、Top-C 节点及其边；完整数量看网络表。

## 5. 命令行与缓存

```bash
pex88 parasitics <job_id> --json
pex88 parasitics <job_id> --net VOUT
pex88 parasitics <job_id> --refresh
```

分析缓存在 `~/.pex88/cache/parasitics/`，key 含源文件 mtime/size 与解析器版本。`--refresh` 忽略缓存。

## 6. 数值解读

- RC 是 R × C，不是 SPICE 延迟；不要当作时序签核。
- DSPF 可能已被 TICER 降阶；与提取报告及 `split_source` 对照。
- 耦合值与场求解器可能有差异，取决于提取设置与地网定义；把查看器当作相对参考。

降阶 RC 的精度-代价研究见 [RC 设置](rc-setup.md)。
