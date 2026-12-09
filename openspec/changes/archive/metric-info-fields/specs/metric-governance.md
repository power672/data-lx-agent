# metric-governance 增量（B3 · 2026-12）

## ADDED Requirement: metric_info 结构

`meta.metric_info` 必须为 12 列：原 5 列（id / name / description / relevant_columns / alias）
+ formula / unit / enabled / version / effective_from / visible_roles / disabled_reason。
既有 5 列的类型与可空性不得改动。

### Scenario: 旧数据可读
- Given 表内已有仅含原 5 列的指标行
- When 执行迁移脚本
- Then 旧行 enabled=1、version=1，读取不报错

## ADDED Requirement: 停用指标的存储与召回

enabled=false 的指标必须写入 MySQL（治理留档），但不得进入向量索引。

### Scenario: 重建时排除
- Given 1 个指标 enabled=false
- When 重建指标向量
- Then Qdrant 点数比全启用时少 1，且该指标仍在 MySQL 中

## ADDED Requirement: 配置层日期类型

配置 YAML 的 effective_from 为 ISO 字符串（YYYY-MM-DD）；实体层为 datetime.date。
转换必须在构造实体时显式完成，格式错误抛 ValueError，不得依赖数据库隐式转换。

### Scenario: 坏值必须报错
- Given effective_from='2026/12/01'
- When 构造实体
- Then 抛 ValueError，且不写入数据库
