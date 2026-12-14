# 验收结论：retire-status-markers

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-14 |
| 范围 | 清除 9 份基线里的 7 处手工状态标记 |
| 手段 | 4 处走 delta（2 RENAMED + 2 MODIFIED）；3 处文件前言手改 |

## 一、delta 处理（4 处，归档时生效）

| # | 能力 | 位置 | 操作 | 验证 |
|---|---|---|---|---|
| 1 | conversation-storage | `归属契约（status: 待实现 M1） [L0]` | RENAMED | FROM 与基线逐字节一致；`--deltas-only` 显示 rename.from/to 正确 |
| 2 | retrieval-contract | `三路缺一不可（status: 已实现 2026-12-10） [L0]` | RENAMED | 同上 |
| 3 | query-api | 请求体契约的 `scope` 行 | MODIFIED | 逐行 diff 仅 1 行变化；Scenario 2/2 与基线一致 |
| 4 | sql-security | 四道防线的第 4 行 | MODIFIED | 逐行 diff 仅 1 行变化；Scenario 2/2 与基线一致 |

`openspec show retire-status-markers --json --deltas-only` 实测：deltaCount=4，
2 RENAMED + 2 MODIFIED，spec 名分别为 conversation-storage / retrieval-contract /
query-api / sql-security。

## 二、前言手改（3 处，delta 无对应操作段）

| # | 文件 | 改前 | 改后 |
|---|---|---|---|
| 1 | org-scope-auth:4 | `> **status: 待实现（M1）** —— 本文件定义契约，实现前不得声称"已有权限"。` | `> 本文件只定义契约，不记录实现状态；状态见 openspec/roadmap/11-进度总览.md。` |
| 2 | metric-governance:4 | `> **status: 部分实现** —— 口径已在 conf/meta_config*.yaml 定义，版本/启用字段待 M0-5 落地。` | `> 口径已在 conf/meta_config*.yaml 定义；实现状态见 openspec/roadmap/11-进度总览.md。` |
| 3 | semantic-slots:5 | `> 落地 C5（path 前缀）与 C6（时间键）。status: 已实现（2026-12-10 归档，节点 resolve_org / resolve_time）` | `> 落地 C5（path 前缀）与 C6（时间键）。2026-12-10 归档，节点 resolve_org / resolve_time。` |

说明：第 3 处在删除 status 片段后补了一个句末句号——删掉 status 后该句缺句末标点。
这是本变更里唯一一处「非纯删除」的字符改动，特此记录。

## 三、验证结果

| 检查 | 期望 | 实测 |
|---|---|---|
| `grep 'status:' openspec/specs/*/spec.md`（归档前） | 4 处 | 4 处：conversation-storage:32、retrieval-contract:29、query-api:50、sql-security:20 |
| `openspec validate retire-status-markers` | valid | valid |
| `openspec show --deltas-only` deltaCount | 4 | 4 |
| `openspec validate --specs` | 9 passed | 9 passed |
| 三份手改文件各改动行数 | 1 删 1 增 | 各 1/1 |

归档后应变为 `grep 'status:' → 0 处`，该断言在 B9a 执行。

## 结论

delta 与手改均已完成且验证通过，可归档。
