# 批量提参

`pex88 batch` 把 cell、corner、format、level 四个列表展开成逐个任务，适合标准单元库表征与多角点对比。

## 1. 矩阵

矩阵是四者的笛卡尔积：

```text
cells × corners × formats × levels
```

省略某项时取工艺默认值。默认上限 64 个任务；超过会拒绝，需拆分或显式调大 `--limit`。

## 2. cell 列表

```bash
--cells INV_X2,NAND2_X1
# 或
--cells-file cells.txt
```

`cells.txt` 每行一个 cell；空行与 `#` 注释会被忽略。所有 cell 共用同一个 library 与 cds.lib。

## 3. 先 dry-run

```bash
pex88 batch --technology t28 \
  --lib MyLib --cdslib /work/<user>/cds.lib \
  --cells-file cells.txt --corners nominal \
  --formats dspf --levels gate --dry-run --json
```

dry-run 只打印展开后的矩阵，不提交。先核对 cell 名、角点名与格式，再正式跑。

## 4. 正式提交

```bash
pex88 batch --technology t12 \
  --lib MyLib --cdslib /work/<user>/cds.lib \
  --cells-file cells.txt --corners typical,rcworst \
  --formats dspf --levels tran \
  --power-nets "VDD VSS" --threads 16 \
  --auto-schrc-plan --json
```

每个任务在对应工艺的输出根下有自己的目录。命令提交后即返回；用 `pex88 list` 或 Web 页面看进度。

## 5. 监控

```bash
pex88 list --json
pex88 status <job_id>
pex88 log <job_id> -f
```

页面显示同样的任务、进度、ETA 与逐阶段 CPU。失败任务会向共享问题库写摘要；`pex88 triage` 可分组查看。

## 6. 产物与视图

- DSPF 任务可用 **View RC results**。
- `--auto-schrc-plan` 为每个 DSPF 任务生成默认 RC plan，矩阵结束时 plan 已就绪。
- `pex88 rc-view-batch` 为同一 cell 的多个任务 (通常每个角点一个) 创建降阶 RC 视图。

## 7. 实用建议

- 先跑一个 cell、一个角点，确认 LVS 与 DSPF 后再扩展。
- 矩阵控制在 64 个任务以内；按角点或格式拆批，不要一次排几百个。
- `--threads` 是单任务并行度，不要每个任务都给很大；队列本身已并行多个任务。
- 某个 cell 失败时只重提该 cell，不要重跑整个矩阵。
