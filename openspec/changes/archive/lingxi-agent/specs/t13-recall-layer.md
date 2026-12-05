# T13 · 召回层（关键词抽取 + 三路召回）

## 目标

实现问题理解 + 三路并行召回：jieba 关键词抽取，以及字段（Qdrant 向量）、指标（Qdrant 向量）、取值（ES 全文）三路召回。

## 交付物

### 1. `app/agent/nodes/extract_keywords.py`（纯函数，约束 L5）

- jieba TF-IDF 抽取：`jieba.analyse.extract_tags(query, allowPOS=allow_pos)`
- `allow_pos` 词性元组（n/nr/ns/nt/nz/v/vn/a/an/eng/i/l）
- 合并去重：`keywords = list(set(extract_tags_result + [query]))`
- 输出 `writer({"stage": "提取查询关键词"})`
- 返回 `{"keywords": keywords}`

### 2. `app/agent/nodes/recall_column.py`

1. LLM 扩展关键词（`extend_keywords_for_column_recall.prompt` + `JsonOutputParser`）
2. 合并去重 `keywords = set(jieba_keywords + llm_result)`
3. 逐关键字 `embedding_client.aembed_query(keyword)` → `column_qdrant_repository.search(embedding)`
4. 按 `payload["id"]` 去重
5. 返回 `{"retrieved_columns": list}`

### 3. `app/agent/nodes/recall_metric.py`

同 recall_column，走 `metric_qdrant_repository.search`，返回 `retrieved_metrics`。

### 4. `app/agent/nodes/recall_value.py`

1. LLM 扩展关键词（`extend_keywords_for_value_recall.prompt`）
2. 逐关键字 `value_es_repository.search(keyword)`
3. 按 `value["id"]` 去重
4. 返回 `{"retrieved_values": list}`

### 5. repository `search` 方法扩展

- `column_qdrant_repository.search(embedding, score_threshold=0.6, limit=5) -> list[ColumnInfoQdrant]`（`query_points`）
- `metric_qdrant_repository.search(embedding, score_threshold=0.6, limit=20) -> list[MetricInfoQdrant]`
- `value_es_repository.search(keyword, threshold=0.6, limit=5) -> list[ValueInfoEs]`（ES match 查询）

## 关键约束

- **约束 L2**：三路 recall 节点签名严格 `async def xxx(state, runtime: Runtime[DataAgentContext])`，LLM / embedding / repository 全部从 `runtime.context` 获取，**不 import 全局单例**。
- **约束 L5**：extract_keywords 无副作用纯函数。
- **约束 L6**：每个节点 `writer({"stage": "..."})`。
- **约束 L7**：try/except + raise，失败可观测。

## 验收标准

- [ ] 三路 recall 按 id 去重，无重复
- [ ] 节点从 `runtime.context` 获取依赖，无全局单例 import
- [ ] `extract_keywords` 纯函数（仅依赖 state，无 IO）
- [ ] Qdrant/ES `search` 返回正确 payload 类型
- [ ] 每节点输出 `stage` 进度
