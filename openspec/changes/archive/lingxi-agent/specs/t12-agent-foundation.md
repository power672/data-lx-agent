# T12 · 智能体基础骨架

## 目标

搭建智能体运行所需的全部基础组件：状态定义、运行时上下文、LLM 工厂、提示词加载器，以及 7 个提示词文件。

## 交付物

### 1. `app/agent/state.py` — 图状态定义（约束 L1）

```python
class ColumnInfoState(TypedDict):   # name/type/role/examples/description/alias
class TableInfoState(TypedDict):    # name/role/description/columns
class MetricInfoState(TypedDict):   # name/description/relevant_columns/alias
class DateInfoState(TypedDict):     # date/weekday/quarter
class DBInfoState(TypedDict):       # dialect/version

class DataAgentState(TypedDict):
    query: str
    keywords: list[str]
    retrieved_columns: list[ColumnInfoQdrant]
    retrieved_metrics: list[MetricInfoQdrant]
    retrieved_values: list[ValueInfoEs]
    table_infos: list[TableInfoState]
    metric_infos: list[MetricInfoState]
    date_info: DateInfoState
    db_info: DBInfoState
    sql: str
    error: str | None
    retry_count: int   # 约束 L4：纠错重试计数
```

**约束 L1 要求**：全字段 TypedDict 强类型，禁止裸 dict / Any。
**约束 L4 要求**：`retry_count: int` 必须存在，供 correct_sql 累加。

### 2. `app/agent/context.py` — 运行时上下文（约束 L2）

```python
class DataAgentContext(TypedDict):
    llm: BaseChatModel                       # 新增：可注入，测试用 Fake LLM
    embedding_client: HuggingFaceEmbeddings
    column_qdrant_repository: ColumnQdrantRepository
    metric_qdrant_repository: MetricQdrantRepository
    value_es_repository: ValueEsRepository
    meta_mysql_repository: MetaMysqlRepository
    dw_mysql_repository: DWMysqlRepository
```

> **对文档的改进**：文档的 context 不含 `llm`（节点直接 import 全局单例）。为支持 Mock LLM 方案（测试时传入 Fake LLM 无需 monkeypatch），将 `llm` 纳入 context。节点一律从 `runtime.context["llm"]` 获取。

### 3. `app/agent/llm.py` — LLM 工厂

```python
def get_llm() -> BaseChatModel:
    return init_chat_model(model=app_config.llm.model_name,
                           api_key=app_config.llm.api_key, temperature=0)
```

`temperature=0` 保证 SQL 生成确定性。真实调用由调用方在组装 context 时执行；测试时用 `FakeListChatModel` 替代。

### 4. `app/prompt/prompt_loader.py` — 提示词加载

```python
def load_prompt(name: str) -> str:
    return (Path(__file__).parents[2] / "prompts" / f"{name}.prompt").read_text(encoding="utf-8")
```

> 位置裁定：`app/prompt/prompt_loader.py`（`parents[2]` 指向项目根，`prompts/` 在根目录）。修正文档「根目录 prompt/」的矛盾。

### 5. `prompts/` 下 7 个 `.prompt` 文件

- `extend_keywords_for_column_recall.prompt`
- `extend_keywords_for_metric_recall.prompt`
- `extend_keywords_for_value_recall.prompt`
- `filter_metric_info.prompt`
- `filter_table_info.prompt`
- `generate_sql.prompt`
- `correct_sql.prompt`

## 验收标准

- [ ] `import app.agent.state / context / llm` 无错
- [ ] `DataAgentState` 含 `retry_count: int`，全字段强类型
- [ ] `DataAgentContext` 含 `llm` 字段
- [ ] `load_prompt("generate_sql")` 读回对应内容
- [ ] `get_llm()` 成功构造 `ChatDeepSeek`
- [ ] 7 个 prompt 文件均存在且非空
