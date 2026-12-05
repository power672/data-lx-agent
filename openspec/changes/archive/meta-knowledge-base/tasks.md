# Tasks: 灵犀知识库（Meta Knowledge Base）

> 执行顺序按依赖关系排定。本阶段任务编号从 T7 开始（承接 Foundation 层 T1–T6）。

## 依赖关系

```
T7 配置结构 + 业务实体 ──┬──> T9 MetaKnowledgeService（编排）
                          │
T8 数据访问层 repositories ─┘
                          │
T10 入口脚本 ──────────────┘（依赖 T9）
T11 集成验证（端到端）
```

## 任务清单

| ID | 任务 | spec 文件 | 依赖 | 内容概要 |
| --- | --- | --- | --- | --- |
| T7 | 配置结构与业务实体 | specs/t7-config-and-models.md | T1–T6 | meta_config.py 结构定义 + meta_config.yaml + ValueInfoEs/ColumnInfoQdrant/MetricInfoQdrant |
| T8 | 数据访问层 repositories | specs/t8-repositories.md | T5, T6 | dw/meta/qdrant×2/es 五个 repository |
| T9 | 核心业务服务 | specs/t9-meta-knowledge-service.md | T7, T8 | MetaKnowledgeService 编排全流程 |
| T10 | 同步脚本入口 | specs/t10-build-script.md | T9 | build_meta_knowledge.py（argparse） |
| T11 | 集成验证 | specs/t11-integration-test.md | T10 | 端到端 + 幂等 + 性能验证 |

## 各任务关键点

### T7 配置结构与业务实体
- `app/conf/meta_config.py`：`ColumnConfig` / `TableConfig` / `MetricConfig` / `MetaConfig`（dataclass + OmegaConf structured）
- `conf/meta_config.yaml`：5 张表（dim_region/dim_customer/dim_product/dim_date/fact_order）+ 指标定义
- 业务实体：`app/models/es/value_info_es.py`、`app/models/qdrant/column_info_qdrant.py`、`app/models/qdrant/metric_info_qdrant.py`（TypedDict）

### T8 数据访问层
- `dw_mysql_repository`：`get_column_types`（show columns）、`get_column_values`（distinct + LIMIT，默认 100）
- `meta_mysql_repository`：save 系列 + get 系列 + 清空方法（幂等约束）
- `column_qdrant_repository`：`ensure_collection` + `upsert_embedding`（**补分批**）
- `metric_qdrant_repository`：`ensure_collection` + `upsert_embeddings`
- `value_es_repository`：`ensure_index` + `upsert_values`

### T9 核心业务服务
- `MetaKnowledgeService.build(config_path)` 编排 6 步流程
- 内聚幂等：同步前清空 MySQL 4 表 + 重建 Qdrant 集合 + 重建 ES 索引

### T10 入口脚本
- `build_meta_knowledge.py`：argparse 解析 `-c`，调用 `MetaKnowledgeService.build`

### T11 集成验证
- 端到端跑通 + 幂等（跑两遍数据量不变）+ 性能（LIMIT/batch_size 生效）

## 建议执行批次

- **批次 1**：T7（配置 + 实体，无依赖风险）
- **批次 2**：T8（repositories，依赖 T5/T6 已就绪）
- **批次 3**：T9 + T10（服务 + 脚本，可合并验证）
- **批次 4**：T11（端到端验收）

## 完成定义（DoD）

每个任务满足其 spec.md 全部验收标准，且 T11 通过幂等性与性能验证，未违反 proposal.md 中 K1–K3 约束。
