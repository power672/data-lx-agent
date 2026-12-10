# 验收结论：openspec-compliance

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-10 |
| 验收人 | lead |
| 范围 | T1–T4：9 份基线改写为 Requirement/Scenario 结构 |
| 代码影响 | 仅 check_contracts.py 探针③ 支持三级标题（`##` 与 `###`） |

## 逐条核验

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | `openspec validate --specs` | 9 passed | 9 passed / 0 failed |
| 2 | 每份 requirements | > 0 | 3/4/5/5/6/7/8/8/14 |
| 3 | 表格行数 | 改写前后相等 | 全部相等 |
| 4 | `[L0]` 条款计数 | 10 | 10（探针③ 未掉） |
| 5 | `openspec archive` 端到端 | 成功合并 | `+1 added / ~0 / -0` |
| 6 | 合并后表格 | 未破坏 | 5 → 5 |
| 7 | 还原 | 逐行无损 | 一致 |

## 语义零新增

所有新增的 SHALL 陈述与 Scenario 均逐条溯源至改写前原文，明细见 `progress.md`。
实测新增 SHALL 68 条、Scenario 85 条（64 条新写、21 条由原文转换），
**不可溯源 0 条**；2 条属推导/强调措辞（会话接口返回体、六项逐条可验），
语义与原文一致，已记录。

## 已知限制

1. 2 条 `>500 字符` WARNING（eval-contract 的用例集表、sse-protocol 的核心字段），
因整张表格计入需求正文。不阻断，不处理。
2. 探针④ 的检测边界不变：仅能发现「有 delta 文件但 changelog 未留痕」。

## 结论

通过，可归档。9 份基线全部符合 OpenSpec 结构要求，`openspec archive` 已可用：
归档时 delta 自动并入基线，**手工合并 delta 环节取消**。
