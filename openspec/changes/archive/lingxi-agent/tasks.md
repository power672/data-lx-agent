# Tasks: 灵犀智能体（LangGraph 工作流）

## 任务拆分（T12 – T16）

依赖关系与执行顺序：

```
T12（基础骨架：state/context/llm/prompt_loader/prompts）
  ↓
T13（召回层：extract_keywords + 三路 recall + repository.search 扩展）
  ↓
T14（融合过滤层：merge + filter_table/metric + add_extra_context + repository 扩展）
  ↓
T15（SQL 生成执行层：generate/validate/correct/execute + dw repository 扩展）
  ↓
T16（图组装 graph.py + 集成测试）
```

---

### T12 · 智能体基础骨架

**依赖**：T1–T11（Foundation + 知识库）

**内容**：
1. `app/agent/state.py`：定义 `DataAgentState` + 5 个子状态（`ColumnInfoState` / `TableInfoState` / `MetricInfoState` / `DateInfoState` / `DBInfoState`），全部 `TypedDict` 强类型（约束 L1）。
2. `app/agent/context.py`：定义 `DataAgentContext`（TypedDict），含 embedding_client + 5 个 repository（约束 L2）。
3. `app/agent/llm.py`：用 `init_chat_model` 初始化 DeepSeek（`temperature=0`）。
4. `app/prompt/prompt_loader.py`：`load_prompt(name)` 用 `Path(__file__).parents[2] / "prompts"` 加载 `.prompt` 文件。
5. `prompts/` 下 7 个提示词文件：
   - `extend_keywords_for_column_recall.prompt`
   - `extend_keywords_for_metric_recall.prompt`
   - `extend_keywords_for_value_recall.prompt`
   - `filter_metric_info.prompt`
   - `filter_table_info.prompt`
   - `generate_sql.prompt`
   - `correct_sql.prompt`

**验收标准**：
- [ ] `import app.agent.state / context / llm` 无错
- [ ] `DataAgentState` 全字段强类型，无裸 dict
- [ ] `load_prompt("generate_sql")` 能读回对应文件内容
- [ ] `llm` 对象成功初始化（DeepSeek）

---

### T13 · 召回层（关键词抽取 + 三路召回）

**依赖**：T12

**内容**：
1. `app/agent/nodes/extract_keywords.py`：jieba TF-IDF 抽取（纯函数，约束 L5），`allowPOS` 词性过滤，`keywords = set(extract_tags(query) + [query])` 去重。
2. `app/agent/nodes/recall_column.py`：LLM 扩展关键词 → `embedding_client.aembed_query` → `column_qdrant_repository.search()` 召回，按 `id` 去重。
3. `app/agent/nodes/recall_metric.py`：同上，走 metric 向量库。
4. `app/agent/nodes/recall_value.py`：LLM 扩展关键词 → `value_es_repository.search()` 全文召回，按 `id` 去重。
5. repository 扩展 `search` 方法：
   - `column_qdrant_repository.search(embedding, score_threshold=0.6, limit=5)`
   - `metric_qdrant_repository.search(embedding, score_threshold=0.6, limit=20)`
   - `value_es_repository.search(keyword, threshold=0.6, limit=5)`（ES match 查询）

**验收标准**：
- [ ] 三路召回各自按 `id` 去重，无重复
- [ ] 每个节点输出 `writer({"stage": ...})` 进度
- [ ] Qdrant `search` 返回 `list[ColumnInfoQdrant]` / `list[MetricInfoQdrant]`
- [ ] ES `search` 返回 `list[ValueInfoEs]`

---

### T14 · 融合过滤层

**依赖**：T13

**内容**：
1. `app/agent/nodes/merge_retrieved_info.py`：六步融合（指标→列、取值→列、列→表分组、补主外键、转 TableInfoState、转 MetricInfoState），含 3 个纯函数 `convert_*`（约束 L5）。
2. `app/agent/nodes/filter_table.py`：LLM 过滤表/字段（`yaml.dump` 序列化，`allow_unicode=True, sort_keys=False`）。
3. `app/agent/nodes/filter_metric.py`：LLM 过滤指标。
4. `app/agent/nodes/add_extra_context.py`：补充时间信息（date/weekday/quarter）+ 数据库信息（dialect/version）。
5. repository 扩展：
   - `dw_mysql_repository.get_db_info()`（version + dialect）
   - 统一 `meta_mysql_repository.get_key_column_by_table_id`（沿用第 5 章命名，修正文档复数笔误）

**验收标准**：
- [ ] merge 正确补全指标相关字段、取值对应字段、主外键字段
- [ ] filter 节点用 `yaml.dump(..., allow_unicode=True, sort_keys=False)`
- [ ] `get_db_info` 返回 `{"version": ..., "dialect": "mysql"}`
- [ ] 无副作用转换函数可独立单测

---

### T15 · SQL 生成执行层

**依赖**：T14

**内容**：
1. `app/agent/nodes/generate_sql.py`：LLM 生成 SQL（`StrOutputParser`，5 个输入变量）。
2. `app/agent/nodes/validate_sql.py`：`EXPLAIN` 校验，成功 `error=None`，失败 `error=str(e)`（约束 L3.1）。
3. `app/agent/nodes/correct_sql.py`：LLM 修正 SQL（7 个输入变量，含 sql + error）。
4. `app/agent/nodes/execute_sql.py`：只读白名单拦截（约束 L3.2）+ 执行，`writer({"result": result})`。
5. repository 扩展：
   - `dw_mysql_repository.validate_sql(sql)`（`EXPLAIN`）
   - `dw_mysql_repository.execute_sql(sql)`（返回 `list[dict]`，用 `mappings()`）

**验收标准**：
- [ ] `validate_sql` 用 `EXPLAIN`，不真正执行
- [ ] `execute_sql` 拦截非 SELECT 语句（白名单）
- [ ] 只读白名单拦截逻辑有单测覆盖
- [ ] `execute_sql` 返回 `list[dict]`（`dict(row)` 形式）

---

### T16 · 图组装 + 集成测试

**依赖**：T15

**内容**：
1. `app/agent/graph.py`：`StateGraph(state_schema=DataAgentState, context_schema=DataAgentContext)`，组装 12 节点 + 条件分支（**修正为 L4 的循环 + 重试上限**）。
2. 条件分支函数 `decide_next_node(state)`：`error is None → execute_sql`，否则 → `correct_sql`；重试计数达上限 → 终止。
3. 集成测试脚本：`graph.astream(input=state, context=context, stream_mode="custom")` 流式输出。

**验收标准**：
- [ ] 图能正确编译（`graph_builder.compile()`）
- [ ] 条件分支按 `error` 正确流转
- [ ] 纠错循环重试上限 = 3，超限终止不卡死
- [ ] 流式输出包含 `stage` 进度 + 最终 `result`

---

## 执行批次建议

| 批次 | 任务 | 说明 |
|---|---|---|
| Batch 1 | T12 | 骨架，可先行 |
| Batch 2 | T13 | 召回层，依赖 T12 |
| Batch 3 | T14 + T15 | 融合 + SQL 层，依赖 T13 |
| Batch 4 | T16 | 图组装 + 集成测试，收尾 |

## DoD（Definition of Done）

- [ ] 全部 6 条约束（L1–L7）落地，无违反
- [ ] 12 节点 + 条件分支全部实现，图可编译
- [ ] 文档隐患（L4 循环、L3 白名单、命名统一、TypedDict 拼写）全部修正
- [ ] 集成测试跑通（含 LLM 调用，key 已配置或 mock 方案已确认）
