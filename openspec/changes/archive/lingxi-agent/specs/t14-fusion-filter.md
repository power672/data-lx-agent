# T14 · 融合过滤层

## 目标

实现召回信息融合 + 表/指标过滤 + 附加上下文。

## 交付物

### 1. `app/agent/nodes/merge_retrieved_info.py`

六步融合 + 3 个纯函数转换（约束 L5）：
1. 指标→列：遍历 retrieved_metrics 的 relevant_columns，缺失字段查 meta 补入
2. 取值→列：遍历 retrieved_values，缺失字段查 meta 补入，值并入 examples
3. 列→表分组：`table_to_column_map: dict[table_id, list[ColumnInfoQdrant]]`
4. 补主外键：每表 `get_key_column_by_table_id`（沿用第 5 章命名，修正文档复数笔误）
5. 转 `TableInfoState`（`convert_column_info_from_qdrant_to_state` + `convert_column_info_from_mysql_to_qdrant`）
6. 转 `MetricInfoState`（`convert_metric_info_from_qdrant_to_state`）

### 2. `app/agent/nodes/filter_table.py`

LLM 过滤表/字段：`yaml.dump(table_infos, allow_unicode=True, sort_keys=False)` → LLM → 按返回结果过滤（浅拷贝遍历移除）。

### 3. `app/agent/nodes/filter_metric.py`

LLM 过滤指标，逻辑同 filter_table。

### 4. `app/agent/nodes/add_extra_context.py`

补充 `DateInfoState`（date/weekday/quarter）+ `DBInfoState`（`dw_mysql_repository.get_db_info()`）。

### 5. repository 扩展

- `dw_mysql_repository.get_db_info() -> dict`（`select version()` + `dialect.name`）

## 验收标准

- [ ] merge 正确补全指标相关字段 / 取值对应字段 / 主外键字段
- [ ] filter 用 `yaml.dump(..., allow_unicode=True, sort_keys=False)`
- [ ] `get_db_info()` 返回 `{"version": ..., "dialect": "mysql"}`
- [ ] 三个 convert_* 转换函数为纯函数
