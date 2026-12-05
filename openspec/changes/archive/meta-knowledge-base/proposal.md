# Proposal: 灵犀知识库（Meta Knowledge Base）

## Why

Foundation 层（T1–T6）已完工，客户端管理器与元数据模型就绪。现在需要构建**灵犀知识库**——把数据仓库（dw 库）的表结构、字段、指标元数据，以及维度字段取值，同步到 MySQL（meta 库持久化）、Qdrant（向量索引）、Elasticsearch（全文索引），为上层智能体的三路召回提供数据基础。

## What Changes

本阶段交付**知识库构建能力**，对应原需求文档第 5 章：

- 同步配置 `meta_config.yaml`（表/字段/指标定义 + 字段取值是否建全文索引）
- 配置结构定义 `app/conf/meta_config.py`
- 入口脚本 `app/scripts/build_meta_knowledge.py`（argparse 解析 `-c` 配置路径）
- 业务服务 `MetaKnowledgeService`（编排：加载配置 → 表入库 → 字段向量 → 取值全文 → 指标入库 → 指标向量）
- 数据访问层 repositories：`dw_mysql_repository`、`meta_mysql_repository`、`column_qdrant_repository`、`metric_qdrant_repository`、`value_es_repository`
- 三个业务实体：`ValueInfoEs`、`ColumnInfoQdrant`、`MetricInfoQdrant`

## 范围边界

- **在范围内**：元数据入库（MySQL）、字段/指标向量索引（Qdrant）、维度取值全文索引（ES）、同步脚本入口
- **不在范围内**：智能体检索逻辑（第 6 章）、API 接口（第 7 章）、前端（第 8 章）

## 底层约束（本阶段新增，不可违反）

除遵守 `openspec/project.md` 全部铁律外，本阶段额外强制以下约束：

### 约束 K1 · 幂等性（Idempotency）

同步脚本必须可重复运行，重复运行不得产生脏数据：

- **Qdrant**：集合写入采用**清空重建**策略——每次同步前删除旧集合数据（或删除集合后重建），保证同一批元数据只存在一份向量，杜绝 uuid4 随机 id 导致的重复点。
- **Elasticsearch**：索引写入前先**删除并重建索引**（或按固定 id 覆盖写），杜绝 bulk 重复插入。
- **MySQL（meta 库）**：`table_info` / `column_info` / `metric_info` / `column_metric` 四表在同步前**清空**（主键固定，天然可覆盖，但需清空避免残留已删除的旧元数据）。

> 设计说明：文档原实现用 `uuid.uuid4()` 生成 Qdrant 点 id，重复运行会不断新增重复点，这是明确要修正的缺陷。本阶段采用「清空重建」统一保证幂等。

### 约束 K2 · 性能与资源保护

- **字段示例值读取**：`get_column_values` 必须带 `LIMIT`（默认 100），ES 全文索引取值场景可传更大值但必须有上限，禁止无限制全表扫描。
- **Embedding 分批**：调用向量化（`aembed_documents`）时必须分批处理（`batch_size=10`），防止一次性向量化大量文本导致内存溢出或超时。
- **Qdrant upsert 分批**：`column_qdrant_repository` 的 upsert 必须分批写入（文档原实现此处分批缺失，需补齐）。
- **ES bulk 分批**：`value_es_repository` 的 upsert 分批写入（`batch_size=20`）。

### 约束 K3 · 数据正确性

- 字段 `type` 从 dw 库真实表结构（`show columns`）获取，不得硬编码。
- `column_info.id` 格式 `"{table_name}.{column_name}"`，`table_id` 为表名。
- `column_metric` 关联用 `relevant_columns` 中 `"表名.字段名"` 作为 `column_id`。
- `metric_info.id` 为指标名。

## 验收总纲

同步脚本执行后：
1. meta 库 4 张表有数据，且重复执行后数据量不变（幂等）
2. Qdrant 两个集合（`data-lx-agent-column`、`data-lx-agent-metric`）有向量，重复执行后点数不变
3. ES 索引 `data_agent_values` 有文档，重复执行后文档数不变
4. 重复执行全流程无报错
