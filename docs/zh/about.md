# 关于 PEX88

PEX88 是为实验室 EDA 服务器构建的多工艺寄生参数提取工作台。它用一套界面
覆盖四种工艺，并把完整任务记录保存在磁盘上。

## 版本

运行版本显示在页面底部与 `pex88 status` 中。构建日期与源码快照记录在部署
说明里。

## 架构

```text
bin/pex88              CLI 入口
pex88/cli.py           run / batch / prepare / status / log / list / restart
pex88/web.py           本地 HTTP 服务与 JSON API
pex88/jobs.py          队列、worker、job.json、rescan、cancel
pex88/technologies.py  工艺表、角点、格式、层级、deck 路径
pex88/core.py          GF45 StarRC 流程
pex88/backends/        T28 / T12 / GF22 Calibre 流程
pex88/export.py        从 Virtuoso 库导出 GDS/CDL
pex88/preflight.py     cds.lib、cell/view 与工艺检查
pex88/views.py         后仿视图 (DSPF、SPECTRE、CalibreView)
pex88/details.py       View details: 步骤、CPU、Setup、Outputs
pex88/parasitics/      DSPF/SPF 解析、net 指标、缓存与查看器 API
web/                   单页界面
docs/                  本文档
skill/                 Virtuoso 菜单与启动器
```

## 第三方工具

PEX88 调用已安装的 EDA 工具，不包含它们:

- Cadence Virtuoso / Spectre
- Siemens Calibre (xRC / xACT / LVS)
- Synopsys StarRC
- 工艺厂提供的 PDK decks

每个工具与 PDK 都有自己的许可证和 NDA。不要转发 deck、cellmap、模型文件或
提取出的设计数据。

## 许可证

PEX88 源码由实验室维护。发布仓库前必须添加明确的许可证文件；在此之前按
内部软件对待。

## 联系方式

YiDingg, dingyi233@mails.ucas.ac.cn

其它联系信息与 issue 跟踪地址后续补充。
