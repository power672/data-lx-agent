# 验收结论：metric-info-fields（B3）

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-09 |
| 验收人 | lead |
| 范围 | T1–T9：metric_info 扩展 7 列 + ORM/实体/mapper/配置/服务接入 |
| 代码影响 | app/agent/nodes/** 零改动 |

## 逐条核验

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | 表列数 | 12 | 12 |
| 2 | 旧数据 | 6 行、enabled=1、version=1 | 6 / 6 / 6 |
| 3 | enabled=0 读回 | False | False |
| 4 | 迁移幂等 | 第二次新增 0 列、回填 0 行 | 一致 |
| 5 | 停用指标排除 | Qdrant 6→5→6 | 一致 |
| 6 | 日期显式转换 | 入库 DATE、读回 date | 一致 |
| 7 | 坏值 | 抛 ValueError、不写库 | 一致 |
| 8 | 改动范围 | 仅声明文件 | 一致 |

## 偏差与阻塞

- DoD 7 作废：旧 conf/meta_config.yaml 指向 M0 已删除的 dim_region，
  「用旧配置重建知识库」自 M0 起不可能通过，属环境阻塞，由 M0-5 解除。
  该条改由 T7 的隔离验证替代（6→5→6）。
- T2 回填 0 行：NOT NULL DEFAULT 1 在 ADD COLUMN 时已填充旧行，非漏回填。
- T3–T5 的代码随仓库修复提交（7b5c58a）进入仓库，因此前模型层未被 git 跟踪。

## 已知限制（移交 M1）

1. Qdrant 的指标 payload 仍为 5 个字段（id/name/description/relevant_columns/alias），
   未带 visible_roles 与 enabled。M1 做指标级权限时，需扩展 payload 或改为回查 MySQL；
   扩展属独立契约变更，须先登记。
2. conf/meta_config.yaml 仍指向已删除的 dim_region / dim_customer，
   当前不可用于重建；由 M0-5 的 meta_config_chain.yaml 取代。
3. column_metric 关联仍按 metric.name 生成，与 metric_info.id 同名；
   若将来 id 与 name 分离，需同步修改。

## 结论

B3 通过，可归档。归档后 metric_info 为 12 列，M0-5 可写入 24 个指标。
