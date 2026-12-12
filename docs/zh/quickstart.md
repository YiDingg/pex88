# 快速开始

本页带一个新账号从零跑到第一次提取。

## 1. 初始化账号

共享安装位于 `/opt/pex88/current`。每个账号执行一次:

```bash
bash /opt/pex88/current/install.sh
```

这会写入 `~/.pex88/config.json`、token、个人端口和 `~/.local/bin/pex88`。
默认端口是 `8800 + uid % 100`；可在 `config.json` 的 `web_port` 固定端口。

## 2. 启动服务并获取地址

```bash
pex88 restart
pex88 url
```

`pex88 url` 打印不含凭据的本地 Web 地址。将输出中 token 文件路径对应的 token 粘贴到浏览器提示中；服务会将其交换为 HttpOnly cookie，并从地址栏清除凭据。

## 3. 加载 Virtuoso 菜单 (可选)

站点不会写任何 `.cdsinit`。在 CIW 中手工 load:

```skill
load("/opt/pex88/current/skill/pex88_menu.il")
```

打开 layout，然后使用 `PEX88 > Run PEX88...`。Technology 保持 `auto`，
页面会根据库路径或 `data.dm` 推断工艺。

## 4. 从 Web 界面跑第一个任务

1. 选择 **Virtuoso library**，填写 Cell、Library、Layout view、CDL view 和
   cds.lib；或选择 **GDS + CDL files**，填写两个文件路径。
2. 确认 Technology、Format、Level、Corner、Temperature 和 Threads。
3. 库模式先点 **Extract GDS / CDL**。
4. 点 **Start extraction**。
5. 观察任务卡。**View details** 会显示每阶段日志、CPU、Setup 和 Outputs。

DSPF 任务完成后，**View RC results** 会打开寄生查看页: 总览 KPI、Top net 排名、
可搜索的网络表、耦合对与单 net RC 拓扑。SPECTRE 与 CALIBREVIEW 任务当前不保留
DSPF 旁路文件；需要查看时请用 Format = DSPF 重跑。

## 5. 从 CLI 提交

```bash
pex88 run --technology t28 --cell mycell \
  --gds /work/<user>/in/mycell.gds \
  --cdl /work/<user>/in/mycell.cdl \
  --power-nets "VDD VSS" --corner nominal --temp 27 --threads 16 \
  --wait --json
```

批量矩阵:

```bash
pex88 batch --technology t12 --lib mylib \
  --cdslib /work/<user>/cds.lib \
  --cells inv,nand2 --corners rcworst --formats dspf \
  --levels tran --threads 16 --dry-run
```

## 6. 创建后仿视图

任务完成后点 **Create post-view**。视图名为
`pex88_<format>[_<level>]_<corner>_p<temp>C`。

- DSPF 视图是 OA smart view，同时保留 `design.dspf`。
- SPECTRE 视图包含 `netlist.oa`、`spectre.scs`、`netlist` 以及
  `.spectre.pex` / `.pxi`，ADE 与命令行都能用。
- CALIBREVIEW 写入真正的 CalibreView 原理图 (T28 / T12 / GF22)。

同名视图默认不覆盖，确认覆盖提示后才会替换。

## 7. 生成带 RC 的原理图

降阶原理图保留端口与器件，只把 RC 网络压缩，打开和仿真都轻得多。已完成
DSPF 任务的任务卡上点 **Generate schematic with RC**。

1. 选择降阶选项 (KCC、最大节点数、RC 误差)，点 **Generate plan**；进度条
   显示已完成/总 net，当前 net 内还显示消元节点数。
2. 看过 source → reduced 对比后点 **Generate**，生成名为
   `pex88_schrc_<alg>_<gnd>_k<KCC>_...` 的 OA 视图。
3. 在同一对话框点 **Open**；目标视图已存在时会要求明确覆盖。

plan 按 job 与参数缓存，重开对话框或重启服务都不会重算。命令行等价命令是
`pex88 reduce` 与 `pex88 rc-view`，细节见 [RC 降阶](reduction.md)。

## 8. 输出位置

```text
<out_root>/<job_id>_<cell>/
  in/                  GDS 与 CDL
  pdk/                 PDK 规则文件、映射、source.added、xcell
  decks/               lvs.deck 与 pex.deck
  lvs/                 lvs.report、calibre_erc.*、运行中的 svdb/
  out/                 <cell>.dspf (或 .spectre / .calibreview)
  reduction/           schrc plan 与降阶网表
  logs/                成功后为 run.log.gz
  DFM -> PDK           仅 T12: dfm_device 按 ./DFM 查找内部文件
```

Calibre 工艺 (T28/T12/GF22) 成功后删除 `lvs/svdb` (T28 约 150 MB) 并 gzip `run.log`；
失败任务保留两者供排错。v0.6.32 之前的任务保持原扁平布局。

`out_root` 默认是 `/work/<user>/PEX88`。
