# 变更记录

> 日期为 git 入库日；早期变更的实际撰写时间可能更早。

| 日期 | 来源变更 | 合并了什么 |
|---|---|---|
| 2026-12-11 | sql-static-guard | AST 静态校验、行数上限、笛卡尔积拦截、60 秒查询超时（4 条新增 Requirement） |

说明：本能力在 sql-static-guard 之前没有单独的 delta 变更，
基线内容来自早期 foundation-layer 与 harden-closeout（归档于 changes/archive/，
其 delta 用的是平铺 .md 格式，不参与探针④ 比对）。