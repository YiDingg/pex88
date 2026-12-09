# 本地 HTTP API

Web 服务在 `127.0.0.1:<port>` 上提供 JSON API，面向本机自动化，不面向远程客户端。每个请求都要带本账号 token，可放在 `?token=...` 或打开 `pex88 url` 后得到的 cookie 里。

## 1. 认证

```bash
URL=$(pex88 url)
TOKEN=${URL##*token=}
curl -s "http://127.0.0.1:8901/api/config?token=$TOKEN"
```

token 缺失或过期返回 `401`，正文为 `PEX88: unauthorized. Open the URL printed by: pex88 url`。

## 2. GET 接口

| 路径 | 返回 |
|---|---|
| `/api/config` | 版本、端口、路径、KB 版本、偏好 |
| `/api/docs`、`/api/docs/<id>` | 文档包与单页，`?lang=en/zh` |
| `/api/jobs` | 任务列表 |
| `/api/jobs/<id>` | 单个任务记录 |
| `/api/jobs/<id>/details` | 步骤、setup、outputs、totals、失败诊断 |
| `/api/jobs/<id>/log?offset=N` | 从字节偏移开始的日志 |
| `/api/parasitics/<id>` | 寄生分析 (`?net=`、`?refresh=1`) |
| `/api/reduction/<id>/plans` | 已缓存与运行中的 plan |
| `/api/reduction/<id>/plans/<file>` | 单个缓存 plan 的元数据 (不含逐网记录) |
| `/api/browse?path=...` | 文件选择器的目录列表 |
| `/api/infer-tech?lib=...&cdslib=...` | 工艺推断 |

## 3. POST 接口

| 路径 | Body / 用途 |
|---|---|
| `/api/run` | 提交任务，字段同 Web 表单 |
| `/api/prefs` | 保存表单偏好 |
| `/api/lvs` | 保存 LVS 虚拟连接设置 |
| `/api/detect` | 从 CDL 检测引脚/电源地 |
| `/api/extract` | 从库导出 GDS/CDL |
| `/api/export-cdl` | 从库导出 CDL |
| `/api/reduction/<id>/plan` | 生成 plan |
| `/api/reduction/<id>/plans/delete` | 删除缓存 plan |
| `/api/reduction/<id>/check-view` | 检查目标视图是否存在 |
| `/api/reduction/<id>/generate` | 生成降阶视图 |
| `/api/reduction/batch/generate` | 为多个任务生成视图 |
| `/api/jobs/<id>/cancel` | 取消排队/运行中的任务 |
| `/api/jobs/<id>/open-folder` | 在桌面上打开任务目录 |
| `/api/jobs/<id>/create-view` | 创建后仿视图 |
| `/api/jobs/<id>/check-view` | 检查后仿视图名 |

## 4. 示例

```bash
curl -s -X POST "http://127.0.0.1:8901/api/run?token=$TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"technology":"t28","cell":"INV_X2",
       "gds":"/work/me/in/INV_X2.gds",
       "cdl":"/work/me/in/INV_X2.cdl",
       "power_nets":"VDD VSS","corner":"nominal",
       "temp":27,"threads":16,"format":"dspf","level":"gate"}'
```

响应是带 `id` 的任务记录。轮询 `/api/jobs/<id>` 或读 `/api/jobs/<id>/details`。

## 5. 说明

- 服务只绑定 loopback，不要把端口暴露到网络。
- 请求体上限 8 MiB。
- 长操作立即返回，进度通过任务记录报告；`details` 是稳定的轮询端点。
- API 与 PEX88 版本同步演进；字段可能新增，已有字段含义保持不变。
