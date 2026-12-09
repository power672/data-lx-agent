# metric-governance 增量（M0-5 · 2026-12）

## ADDED Requirement: 链式模型元数据范围

元数据必须覆盖 10 张表、24 个指标；其中 20 个 enabled=true，
4 个 enabled=false 且带 disabled_reason（动销率 / 缺货率 / 库存周转天数 / 人效）。

### Scenario: 停用项可解释
- Given 4 个指标依赖尚未造数的数据源
- When 导入元数据
- Then 它们 enabled=false 且 disabled_reason 写明缺什么数据

## ADDED Requirement: 重建幂等

连续两次重建，meta 四表计数与 Qdrant 点数必须完全不变。

### Scenario: 二次重建
- Given 已成功重建一次
- When 再执行一次相同重建
- Then table_info=10、metric_info=24、Qdrant 点数不变
