# PEX88 文档

PEX88 是实验室 EDA 服务器上的多工艺寄生参数提取工作台。它可以从 Virtuoso
库导出 GDS/CDL、运行 LVS、提取 RC 网络，并通过一个 Web 界面、一套 CLI 和一个
Virtuoso 菜单完成四种工艺的后仿视图创建。

## 支持的工艺

| 工艺 | 后端 | 格式 | 层级 |
|---|---|---|---|
| GF45 (45spclo) | StarRC | DSPF | transistor |
| T28 (tsmcN28) | Calibre xRC | DSPF / SPECTRE / CALIBREVIEW | transistor / gate |
| T12 (tsmcN12) | Calibre xACT | DSPF / SPECTRE / CALIBREVIEW | transistor / gate |
| GF22 (cmos22fdsoi) | Calibre xACT | DSPF / SPECTRE / CALIBREVIEW | transistor |

## 三种入口

- **Web 界面**: 每个账号一个本地服务，token 鉴权。执行 `pex88 url` 获取地址。
- **CLI**: `pex88 run`、`pex88 batch`、`pex88 status`、`pex88 restart` 等。
- **Virtuoso 菜单**: 在 CIW 中 load `skill/pex88_menu.il`，菜单读取当前 cell
  并打开预填页面。

## 寄生情况查看

输出为 DSPF/SPF 的已完成任务，任务卡会显示 **View RC results** 按钮。页面
只读分析提取网络，提供:

- 总览 KPI、Top net 排名、电容–电阻散点；
- 可搜索/排序的网络表与 CSV 导出；
- 耦合对表与 Top net 耦合矩阵；
- 单 net 抽屉: C 拆分、R 路径、耦合伙伴、RC 拓扑与两点电阻。

查看器只读 DSPF/SPF。SPECTRE 与 CALIBREVIEW 任务当前不保留 DSPF 旁路文件，
按钮不会出现；需要时用 Format = DSPF 重跑。

## 文档地图

入门:

- **[快速开始](quickstart.md)**: 初始化账号、启动服务、跑第一个任务。
- **[命令行参考](cli.md)**: 全部命令与关键选项。
- **[任务目录与产物](outputs.md)**: 每个文件放在哪、成功后保留什么。

日常使用:

- **[批量提参](batch.md)**: cell × corner × format × level 矩阵。
- **[后仿视图](postsim.md)**: DSPF/SPECTRE/CALIBREVIEW 视图、命名与 ADE 用法。
- **[寄生查看器](parasitics.md)**: RC 总览、耦合、拓扑与 CSV 导出。
- **[RC 降阶](reduction.md)**: plan 选项、缓存、降阶网表与 OA 视图。
- **[工艺与限制](technologies.md)**: 格式、level、角点与各工艺差异。

诊断与运维:

- **[帮助](help.md)**: 症状 → 去哪看，作为排障索引。
- **[失败诊断与共享问题库](problem-library.md)**: `triage`、`help` 与隐私。
- **[管理与共享部署](admin.md)**: 安装、ACL、升级与回滚。
- **[版本说明与迁移](release-notes.md)**: 会影响现有脚本的行为变化。

参考:

- **[本地 HTTP API](api.md)**: 本机自动化接口。
- **[术语表](glossary.md)**: PEX/DSPF/PHDB/xRC/schrc 等术语。
- **[RC 设置研究](rc-setup.md)**: T28 INV 与 Counter 的降阶实测对比。
- **[关于](about.md)**: 版本、架构、第三方工具与许可证。

## 编辑本文档

修改 `docs/` 或 `docs/zh/` 下的 Markdown 后重新构建:

```bash
python tools/build_docs.py
```

命令会生成 `web/docs/docs.json`。Web 服务只读取这个 JSON，运行时不需要
Markdown 包。

## 设计原则

- Web 服务绑定 `127.0.0.1`，使用每用户 token。
- 任务按账号排队，记录写在 `<out_root>/.pex88/jobs`。
- 站点路径与 PDK 位置属于配置，不写死在业务逻辑里。
- 每个任务把输入、deck、日志和输出保存在同一个任务目录。
