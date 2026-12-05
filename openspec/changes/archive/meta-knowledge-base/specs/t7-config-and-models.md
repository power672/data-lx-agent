# T7 · 配置结构与业务实体

## 目标

定义知识库同步配置结构与三个跨系统业务实体的数据结构。

## 数据结构定义

### 1. 配置结构（app/conf/meta_config.py，dataclass + OmegaConf）

```python
@dataclass
class ColumnConfig:
    name: str          # 字段名
    type: str          # 字段类型（从 dw 库反射，不硬编码）
    role: str          # primary_key / foreign_key / measure / dimension
    description: str   # 字段业务描述
    examples: list     # 示例值（可空）
    alias: list        # 同义词/别名
    index: bool        # 是否建立全文索引（维度取值）

@dataclass
class TableConfig:
    name: str          # 表名
    role: str          # fact / dim
    description: str
    columns: list[ColumnConfig]

@dataclass
class MetricConfig:
    name: str          # 指标名（= metric_info.id）
    description: str
    relevant_columns: list[str]  # 关联字段，格式 "表名.字段名"
    alias: list

@dataclass
class MetaConfig:
    tables: list[TableConfig]
    metrics: list[MetricConfig]
```

### 2. 业务实体（TypedDict，跨系统数据契约）

```python
# app/models/es/value_info_es.py — ES 取值文档
class ValueInfoEs(TypedDict):
    id: str          # 取值唯一 id，格式 "{column_id}.{value}"
    value: str       # 字段取值
    type: str
    column_id: str
    column_name: str
    table_id: str
    table_name: str

# app/models/qdrant/column_info_qdrant.py — 字段向量 payload
class ColumnInfoQdrant(TypedDict):
    id: str          # 字段唯一 id，格式 "{table_name}.{column_name}"
    name: str
    type: str
    role: str
    examples: list
    description: str
    alias: list
    table_id: str    # 表名

# app/models/qdrant/metric_info_qdrant.py — 指标向量 payload
class MetricInfoQdrant(TypedDict):
    id: str          # 指标名
    name: str
    description: str
    relevant_columns: list
    alias: list
```

## 核心契约

- **id 格式（约束 K3）**：`column_info.id = "{table_name}.{column_name}"`；`metric_info.id = 指标名`；`column_metric.column_id = "表名.字段名"`。
- **字段 type**：从 dw 库真实表结构反射（`get_column_types`），不硬编码。

## 验收标准

- [ ] 配置结构可被 OmegaConf 结构化解析
- [ ] 三个实体 TypedDict 字段与上方定义一致
