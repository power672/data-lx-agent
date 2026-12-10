# 提案：基线改写为 Requirement/Scenario 结构

## 1. 为什么现在做

`openspec archive` 会重建基线并校验结构，要求：
`## Purpose` + `## Requirements`，每个 `### Requirement:` 正文含 SHALL/MUST，
且至少挂一个 `#### Scenario:`。

实测（2026-12-10，eval-contract 试点两轮）：
补上 SHALL 与 Scenario 后，archive 成功写入
（`Totals: + 1, ~ 0, - 0, → 0`，34 行表格零丢失，SHA 可还原）。

收益具体：归档时 delta 自动并入基线，**不再依赖人工合并**——
本项目已因此漏合并 1 次（semantic-slots → eval-contract）。

## 2. 做什么

把 9 份基线逐份改写为 Requirement/Scenario 结构：

- 每份加 `## Purpose`（一句话）与 `## Requirements`
- 原 `## N. xxx` 标题降为 `### Requirement: xxx`
- **每条 Requirement 补一句含 SHALL 的陈述**
- 每条 Requirement 至少挂一个 `#### Scenario:`（可用现有内容改造）
- 现有 Scenario 的 `- Given` / `- Then` 改为 `- **WHEN**` / `- **THEN**`

## 3. 不做什么

- 不改任何语义、不删任何表格、不删任何条目
- 不改 delta 写法（已验证合规）
- 不改代码

## 4. 验收

| # | 检查 | 期望 |
|---|---|---|
| 1 | `openspec validate --specs` | 9 份全部 ✓，无 ERROR |
| 2 | `openspec list --specs` | 每份 requirements > 0 |
| 3 | 表格行数 | 改写前后逐份相等 |
| 4 | 内容零丢失 | 原 `## ` 标题文字均仍可检索到 |
| 5 | `openspec archive` | 对一份测试变更能成功合并（试点已在 eval-contract 验证过一次；本条验证的是 9 份全部改写后的整体） |

## 5. 风险

| 风险 | 对冲 |
|---|---|
| 改写丢内容 | 逐份记录表格行数，改后比对 |
| SHALL 句子扭曲语义 | 只写"XX SHALL ..."的陈述句，不加新约束 |
| 大文件一次改崩 | 分三批，每批 3 份，改完即验 |
