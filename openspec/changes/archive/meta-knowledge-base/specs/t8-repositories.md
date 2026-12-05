# T8 · 数据访问层 repositories

## 目标

定义 5 个 repository 的核心方法契约，落实幂等（K1）与性能（K2）约束。

## 各 repository 契约

### 1. dw_mysql_repository（数仓只读）

| 方法 | 契约 |
|---|---|
| `get_column_types(table_name) -> dict[str,str]` | 反射表结构，字段名 → 最简类型（裁剪 COLLATE 等后缀） |
| `get_column_values(table_name, column_name, limit=100) -> list[str]` | `select distinct ... limit`，必须有上限（K2） |

### 2. meta_mysql_repository（元数据持久化）

| 方法 | 契约 |
|---|---|
| `save_table_infos / save_column_infos / save_metric_infos / save_column_metric_infos` | 批量 add_all |
| `truncate_all()` | 按外键依赖顺序清空 4 表（先 column_metric 后主表），幂等前提（K1） |
| `get_column_info_by_id(column_id)` | 按主键查询 |
| `get_key_column_by_table_id(table_id)` | 查该表 primary_key/foreign_key 字段 |
| `get_table_info_by_id(table_id)` | 按主键查询 |

### 3. column_qdrant_repository（字段向量）

| 方法 | 契约 |
|---|---|
| `ensure_collection()` / `recreate_collection()` | 集合名 `data-lx-agent-column`，维度=embedding_size，COSINE；recreate 用于幂等（K1） |
| `upsert_embedding(ids, embeddings, payloads, batch_size=10)` | **分批写入**（K2） |

### 4. metric_qdrant_repository（指标向量）

| 方法 | 契约 |
|---|---|
| `ensure_collection()` / `recreate_collection()` | 集合名 `data-lx-agent-metric` |
| `upsert_embeddings(ids, embeddings, payloads, batch_size=5)` | 分批写入 |

### 5. value_es_repository（取值全文）

| 方法 | 契约 |
|---|---|
| `ensure_index()` / `recreate_index()` | 索引名 `data_agent_values`，value 用 ik_max_word 分词；recreate 用于幂等（K1） |
| `upsert_values(value_infos, batch_size=20)` | bulk 分批，`_id` 用 ValueInfoEs.id 保证覆盖写 |

## 核心契约

- **幂等（K1）**：Qdrant/ES 采用「清空重建」策略，MySQL 同步前 truncate_all，保证重复运行数据量不变。
- **性能（K2）**：LIMIT 默认 100、embedding/upsert/bulk 均分批。

## 验收标准

- [ ] 5 个 repository 方法齐全，幂等与分批约束落实
- [ ] 集合名/索引名与上方一致
