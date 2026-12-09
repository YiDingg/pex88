# 失败诊断与共享问题库

任务失败时 PEX88 写一条小摘要。共享库把摘要聚成已知原因，下一位用户不必从原始日志开始。

## 1. 用户操作

```bash
pex88 triage --since 30      # 汇总最近 30 天
pex88 help --list            # 列出全部已知原因
pex88 help calibre_rule_compile
```

`triage` 生成 Markdown 与 JSON 报告。`help <cause_id>` 打印原因、可能修复与阶段。Web 的 **View details** 显示同样的原因与短日志摘录。

## 2. 存了什么

```text
/opt/pex88/pex88_kb/
├── causes.json      规则，带版本
├── inbox/           每个失败任务一条摘要
├── pending/         triage 报告
└── archive/         已复核的摘要
```

摘要含 job id、cell、corner、阶段、错误行与日志路径，不含设计数据或网表。

## 3. 规则

`causes.json` 使用三段式版本。当前共享版本 3.1.0 (20 条)；新增的 `calibre_rule_compile` 覆盖 Calibre 规则编译失败与 INCLUDE 文件缺失。

每条原因有 `id`、`title`、`stage`、`any`/`all`/`none` 模式、`cause`、`fix`、`tags`、`added`。匹配器优先选命中模式最多的原因。

## 4. 隐私与关闭上报

摘要由运行任务的账号写入。用户可在 `~/.pex88/config.json` 关闭：

```json
{"kb_report": false}
```

收件箱是 sticky (`1770`)：用户只能删自己写的摘要。`kb_dir` 可把库指到另一个共享根。

## 5. 上报新失败

诊断显示 `unknown` 时：

1. 保留任务目录，不要删日志。
2. 跑 `pex88 triage --since 7` 找到签名。
3. 把 job id、第一条 ERROR 行与阶段发给维护者。
4. 维护者按 [管理与部署 → 问题库升级](admin.md#问题库升级) 处理。

历史摘要保留当时的分类；新规则不会回溯改写。
