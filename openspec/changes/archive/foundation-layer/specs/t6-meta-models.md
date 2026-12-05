# Spec: T6 元数据模型

## 目标

定义元数据知识库 4 张表的业务实体类、ORM 实体类与类型转换 mapper，为元数据读写（repositories 层）与后续知识库构建/智能体检索提供数据模型基础。

## 需求

### 1. 业务实体类（app/models/）

定义 5 个业务实体类，字段与文档 2.2.1 节一致：

| 实体 | 对应表 | 关键字段 |
| --- | --- | --- |
| `TableInfo` | table_info | id, name, role, description, alias |
| `ColumnInfo` | column_info | id, name, type, role, examples, description, alias, table_id |
| `MetricInfo` | metric_info | id, name, description, relevant_columns, alias |
| `ColumnMetric` | column_metric | column_id, metric_id |
| `ValueInfo` | （维度取值实体） | 字段取值信息（供 ES 全文检索） |

> 注：文档 5.2 节列出的 `value_info.py` 对应维度字段取值实体。

### 1.1 column_metric 主键策略（澄清）

文档 ER 图中 `column_metric` 有 `id`，但表结构定义表中没有 `id` 字段，仅含 `column_id` 与 `metric_id`。本规格裁定采用 **联合主键**：

- 主键 = `(column_id, metric_id)` 联合主键，**不再添加多余的 `id` 字段**。
- 业务实体 `ColumnMetric` 与 ORM 实体均只含 `column_id`、`metric_id` 两字段，二者共同构成主键。

### 2. ORM 实体（app/repositories/mysql/meta/models/）

- 使用 SQLAlchemy 2.0 声明式映射定义 4 张表的 ORM 实体。
- 表名、字段名、类型严格对齐文档：
  - `table_info`：id(varchar64 PK), name(varchar128), role(varchar32), description(text), alias(json)
  - `column_info`：id(varchar64 PK), name(varchar128), type(varchar64), role(varchar32), examples(json), description(text), alias(json), table_id(varchar64 FK)
  - `metric_info`：id(varchar64 PK), name(varchar128), description(text), relevant_columns(json), alias(json)
  - `column_metric`：column_id(FK), metric_id(FK)，联合主键 `(column_id, metric_id)`，无独立 id
- 外键关系：`table_info 1—N column_info`；`column_info N—N metric_info`（经 column_metric）。

### 3. 字段语义角色

- `ColumnInfo.role` 必须能表达四类语义角色：`primary_key` / `foreign_key` / `measure`（度量）/ `dimension`（维度）（约束 C3）。

### 4. Mapper（app/repositories/mysql/meta/mappers/）

- 为每个实体提供 ORM 实体 ↔ 业务实体的双向转换：
  - `table_info_mapper.py`、`column_info_mapper.py`、`metric_info_mapper.py`、`column_metric_mapper.py`
- `json` 类型字段（alias/examples/relevant_columns）在转换时正确序列化/反序列化。
- **JSON 空值兜底**：Mapper 处理 json 字段时，若数据库值为 `NULL` 或反序列化结果为空，必须兜底为 `[]` 或 `{}`（按字段语义：alias/examples/relevant_columns 兜底为 `[]`），**不得返回 `None`**，避免下游遍历时报错。

## 验收标准

**Given** meta 库可连接（T2/T5），ORM 基类已就绪

**When** 执行 `Base.metadata.create_all(engine_meta)`

**Then**
- [ ] 4 张表成功创建，表名与字段严格对齐文档
- [ ] `table_info` 与 `column_info` 建立外键关系，`column_metric` 关联 `column_info` 与 `metric_info`

**When** 构造一个 `TableInfo` 业务实体 → 经 mapper 转 ORM → 写库 → 读回 → 经 mapper 转回业务实体

**Then**
- [ ] 字段值无损往返（含 alias 等 json 字段）

**When** 设置 `ColumnInfo.role = "measure"` 或 `"dimension"`

**Then**
- [ ] 角色值被正确存储与读取

**When** 检查 column_metric 表结构

**Then**
- [ ] 主键为联合主键 `(column_id, metric_id)`，无独立 `id` 字段

**When** mapper 转换一个 json 字段为 `NULL`/空的 ORM 实体

**Then**
- [ ] 反序列化结果为 `[]`（或 `{}`），而非 `None`

---

## 明确不在本任务范围

- 不实现元数据同步脚本（知识库构建，后续任务交付）
- 不实现 repositories 的查询方法（仅定义实体 + mapper + 建表能力）
