# 命令行参考

`pex88` 与 Web UI 共用同一个任务队列。命令行提交的任务会出现在页面上，页面上启动的任务也能用 `pex88 status` 查看。

## 1. 调用方式

```bash
source ~/.bashrc          # 共享安装会把 pex88 加进 PATH
pex88 --version
pex88 --config /path/to/config.json status
```

需要结构化结果时加 `--json`。`run` 与 `batch` 不带 `--wait` 时提交给本账号的 Web 服务；带 `--wait` 时在命令自己的进程里跑完再返回。

## 2. 命令总表

| 命令 | 用途 |
|---|---|
| `run` | 提交一个提参任务 |
| `batch` | 提交 cell × corner × format × level 矩阵 |
| `prepare` | 只导出 GDS/CDL，返回任务目录 |
| `status` | 查看服务状态，或单个任务 |
| `log` | 打印任务日志；`-f` 持续跟随 |
| `list` | 列出任务 |
| `parasitics` | 分析已完成的 DSPF/SPF 任务 |
| `reduce` | 生成降阶 DSPF，不跑仿真 |
| `rc-view` | 用降阶 RC 网表创建 ADE 可实例化的视图 |
| `rc-view-batch` | 为多个任务创建降阶 RC 视图 |
| `template` | 从 `.spf` 生成后仿 Spectre 模板 |
| `triage` | 汇总共享收件箱的失败摘要 |
| `help` | 查看一条已知原因，或列出全部 |
| `detect` | 从 CDL 检测引脚与电源地网 |
| `setup` | 创建/修复本账号的配置、token 与端口 |
| `restart` | 重启本账号的 Web 服务 |
| `url` | 打印带 token 的 Web 地址 |
| `show` | 打印一个配置项 |
| `backup` | 快照、列出、恢复或清理小体积状态文件 |
| `compare` | 判断两份 DSPF/SPF 网表是不是同一个电路 |
| `serve` | 在前台启动 Web 服务 |

## 3. `run`

```bash
pex88 run --technology t28 --cell INV_X2 \
  --gds /work/<user>/in/INV_X2.gds \
  --cdl /work/<user>/in/INV_X2.cdl \
  --power-nets "VDD VSS" --corner nominal --temp 27 \
  --threads 16 --wait --json
```

| 选项 | 含义 |
|---|---|
| `--technology` | `gf45`、`t28`、`t12`、`gf22`，默认 `gf45` |
| `--format` / `--level` | 默认取工艺配置；不支持的组合会被拒绝 |
| `--cell` | 顶层 cell，必填 |
| `--gds` / `--cdl` | 文件模式输入 |
| `--lib` / `--view` / `--cdl-view` / `--cdslib` | 库模式；先导出 GDS 与 CDL |
| `--out-root` | 任务根目录，默认 `/work/<user>/PEX88` |
| `--task-dir` | 复用已准备目录作为**输入来源** |
| `--power-nets` | 电源地名，例如 `"VDD VSS"` |
| `--corner` / `--temp` | 工艺角与温度 (°C) |
| `--threads` | Calibre/StarRC 并行度 |
| `--lvs-virtual-connect` | `off`、`power_ground` (默认)、`all_nets` |
| `--lvs-filter` | 追加 LVS FILTER，例如 `egncap OPEN` |
| `--xcell` / `--hcell` | 额外的黑盒清单，与 PDK 清单合并（gate 级） |
| `--force` | T28/T12 晶体管级遇到 xcell 器件时继续，不弹窗 |
| `--strict` | 配合 `--wait`：任务带 warning 完成时退出码 2 |
| `--auto-schrc-plan` | DSPF 任务完成后自动生成默认 RC plan |

### 提取级别

`--level gate` 是提取设置：xcell 清单里的器件保持黑盒，格式步加 `-g`；
它不再改 `LVS RECOGNIZE GATES`，那条属于 LVS。T28 与 T12 默认 `gate`，需要完整晶体管级网表时加
`--level transistor`；GF45 与 GF22 只有 `transistor`。

T28/T12 晶体管级任务若含 xcell 器件，紧凑模型与同一块金属会被各抽一次，
电容约翻倍。Web 提交前会弹窗询问。

命令行默认直接拒绝，并在错误文本里列出命中的器件 (如 `cfmom_2t x2`)；
加 `--force` (或改用 `--level gate`) 才继续，继续时会向 stderr 打印
`WARNING:`。所有触发过的检查都会写进任务记录 (`warnings`、`xcell_hits`、
`xcell_ack`)，并出现在 `run --wait` 的 JSON 摘要里；`--strict` 把"带 warning
完成"变成退出码 2。
| `--wait` / `--timeout` | 在当前进程运行提参。到达超时后请求取消并等待回收。超时仅约束提参阶段。 |

## 4. `batch`

`batch` 展开矩阵后逐个提交。文件格式与完整示例见 [批量提参](batch.md)。

| 选项 | 含义 |
|---|---|
| `--cells` / `--cells-file` | 逗号/空格列表，或每行一个 cell (`#` 注释可用) |
| `--corners` / `--formats` / `--levels` | 逗号分隔列表；默认取工艺配置 |
| `--limit` | 矩阵上限，默认 64 |
| `--dry-run` | 只打印矩阵，不提交 |
| `--wait` | 在当前进程逐个跑完再汇总 |
| `--strict` | 配合 `--wait`：任何 warning 都按失败处理 |
| `--timeout` | `--wait` 时每个任务的超时 |
| `--auto-schrc-plan` | 每个 DSPF 任务完成后生成默认 plan |

## 5. 查看任务

```bash
pex88 list --json
pex88 status <job_id> --json
pex88 log <job_id> -f
```

不带 id 的 `status` 显示服务状态。`log` 读取任务日志；成功任务的日志可能是 `run.log.gz`，命令仍能正常读取。

## 6. 寄生与降阶

```bash
pex88 parasitics <job_id> --net VOUT --json
pex88 reduce <job_id> --kcc 3 --max-nodes 600 --processes 0   # 0 = 自动
pex88 rc-view <job_id> --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
pex88 rc-view-batch --jobs id1,id2 --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
```

`reduce` 在 `<task>/reduction/` 写 `reduced.dspf`、`reduction.json`、`reduction.csv` 与 `mapping.csv`。`rc-view` 额外创建 OA DSPF 视图；`rc-view-batch` 用于同一 cell 的多个角点。

## 7. 诊断与账号命令

```bash
pex88 triage --since 30          # 汇总共享收件箱的失败
pex88 help --list                # 列出已知原因
pex88 help calibre_rule_compile  # 查看一条原因与修复
pex88 detect --cdl INV_X2.cdl    # 检测引脚与电源地网
pex88 url                        # 本地 Web 地址与 token 文件路径
pex88 restart                    # 重启本账号服务
pex88 backup status              # 存了什么、多少份、多大
pex88 backup list --key token    # 某个对象的全部快照
pex88 backup snapshot --site     # 改 site/access.yaml 之前跑一次
pex88 backup restore --key config.json
```

退出码 `0` 表示成功，`1` 表示已处理的错误，`130` 表示中断。长阶段进度写入任务日志；在终端里看时用 `pex88 log -f`。

## 8. `backup`

`pex88 backup` 在每次写入**之前**给状态文件留一份副本。覆盖哪些对象、
存在哪里见管理员文档第 8 节；命令面如下:

| 动作 | 含义 |
|---|---|
| `status` (默认) | 对象数、份数、总体积、最新时间戳 |
| `list` | `键 / 时间戳 / 原因 / 字节 / 路径` |
| `snapshot` | 拷贝全部覆盖文件；`--site` 只处理策略目录 |
| `restore` | 写回某个快照；覆盖前先给当前版本留一份 |
| `prune` | 清掉超过 `--days` (默认 360) 的快照 |

## 9. `compare`

并行抽取会在两次运行之间重编网号，所以两份 DSPF 直接 `diff` 会出现成百上千行差异，
即使参数完全没变。`compare` 为每个节点算一个结构指纹 (以器件引脚与端口为锚，
做多轮邻域哈希)，按重命名等价来判断:

```bash
pex88 compare old.dspf new.dspf
pex88 compare old.dspf new.dspf --map      # 同时打印节点重命名
pex88 compare old.dspf new.dspf --digits 3 # 数值分桶更粗
```

| 参数 | 含义 |
|---|---|
| `--rounds` | 指纹的邻域轮数，默认 5 |
| `--digits` | 数值分桶保留的有效位数，默认 4 |
| `--map` | 等价时打印节点重命名 |

退出码 `0` 表示等价，`1` 表示不同，`2` 表示文件无法解析。元件数值按多重集比较，
所以即使某个网的结构指纹没变，改过的电阻也会被报出来。
