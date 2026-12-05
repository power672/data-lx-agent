# Proposal: 灵犀智能体（LangGraph 工作流）

## Why

知识库（第 5 章）已构建完成，meta 库、Qdrant、ES 均已灌入元数据。本阶段实现数仓灵犀的核心能力——**NL2SQL 智能体工作流**：接收用户自然语言问题，依次经过「问题理解 → 三路召回 → 信息融合 → 过滤 → 补充上下文 → SQL 生成 → 校验 →（失败）纠错 → 执行」，最终流式返回执行进度与查询结果。

这是整个项目技术难度最高、最依赖大模型（DeepSeek）的环节。

## What

实现一个基于 **LangGraph** 的 12 节点状态机工作流（含 1 个条件分支），涉及：

| 层 | 交付物 |
|---|---|
| 状态定义 | `state.py`（DataAgentState + 5 个子状态）、`context.py`（DataAgentContext） |
| 基础组件 | `llm.py`（DeepSeek 初始化）、`prompt_loader.py`（提示词加载）、`prompts/`（7 个提示词） |
| 召回层 | `extract_keywords` + `recall_column` / `recall_metric` / `recall_value`（三路召回） |
| 融合过滤层 | `merge_retrieved_info` + `filter_table` / `filter_metric` + `add_extra_context` |
| SQL 生成执行层 | `generate_sql` + `validate_sql` + `correct_sql` + `execute_sql` |
| 图组装 | `graph.py`（StateGraph 组装 + 条件分支） |
| 数据访问扩展 | Qdrant/ES 增加 `search` 方法、dw 增加 `get_db_info`/`validate_sql`/`execute_sql` |

## 图结构（固定 12 节点，顺序不可增删）

```
START → extract_keywords
      → {recall_column, recall_metric, recall_value}   # 三路并行召回
      → merge_retrieved_info
      → {filter_metric, filter_table}                  # 并行过滤
      → add_extra_context
      → generate_sql
      → validate_sql
      → [error is None] execute_sql → END
      → [error 非 None] correct_sql → validate_sql ...  # 循环，重试上限约束 L4
```

## 底层约束（本阶段铁律，不可违反）

### 🔒 约束 L1 · State 强类型

`DataAgentState` 及全部子状态（`ColumnInfoState` / `TableInfoState` / `MetricInfoState` / `DateInfoState` / `DBInfoState`）必须用 `TypedDict` 强类型定义，字段类型明确（如 `retrieved_columns: list[ColumnInfoQdrant]`），**禁止使用裸 `dict` / `Any`**。

### 🔒 约束 L2 · 上下文依赖注入

所有 repository / embedding 客户端一律通过 `runtime.context`（`DataAgentContext`）注入，节点函数签名统一为 `async def node(state, runtime: Runtime[DataAgentContext])`。**节点内禁止直接 import 或实例化客户端单例**，保证节点可单测、可复用。

### 🔒 约束 L3 · SQL 只读铁律（承接约束 A，本阶段落地）

1. `validate_sql` 用 `EXPLAIN` 校验（只预演、不真正执行、不产生 IO）。
2. `execute_sql` 执行前必须**只读白名单拦截**：仅允许 `SELECT` / `WITH`（CTE）开头，拦截一切 `INSERT`/`UPDATE`/`DELETE`/`DROP`/`ALTER` 等 DML/DDL。

> ⚠️ 文档原实现**没有只读拦截**（`execute_sql` 直接 `execute(text(sql))`，若 LLM 生成危险 SQL 会真实执行）。这是本阶段必须补强的硬约束。

### 🔒 约束 L4 · 失败纠错重试上限

`correct_sql` 修正后的 SQL 必须**重新进入 `validate_sql` 校验**，形成「校验 → 纠错 → 再校验」循环，且**最大重试次数上限 = 3**。超过上限强制终止并返回明确错误，防止死循环或无限调用 LLM。

> ⚠️ 文档原图结构是 `correct_sql → execute_sql`（直接执行、无二次校验、无重试上限），这是文档的**设计缺陷**。本阶段修正为 `correct_sql → validate_sql` 循环 + 重试计数。

### 🔒 约束 L5 · 纯函数约束

以下节点/函数必须是无副作用的纯函数（不读写外部系统），便于单元测试：
- `extract_keywords`（jieba TF-IDF 抽取，仅依赖 state）
- `merge_retrieved_info` 内的三个 `convert_*` 转换函数（结构映射，无 IO）

### 🔒 约束 L6 · 流式进度约定

每个节点通过 `runtime.stream_writer` 输出 `{"stage": "..."}` 进度，`execute_sql` 最终输出 `{"result": ...}`。字段名 `stage` / `result` / `error` 为前后端约定，**不可更改**（承接约束 E）。

### 🔒 约束 L7 · LLM 调用容错

所有 LLM 调用节点（recall_column/metric/value、filter_table/metric、generate_sql、correct_sql）用 `try/except` 包裹；异常时记录日志并 `raise`，使图失败可观测（不静默吞错）。纠错循环内的异常由 L4 的重试计数统一控制。

## 技术栈锁定

| 组件 | 版本（已安装） |
|---|---|
| langgraph | 1.0.7（Runtime / context_schema / stream_mode="custom" 均可用） |
| langchain | 1.2.7 |
| langchain-deepseek | 1.0.1 |
| langchain-huggingface | 1.2.1 |
| jieba | 0.42.1 |
| PyYAML | 6.0.3 |

## 发现的文档隐患（需在 Apply 阶段修正）

1. **correct_sql → execute_sql 无二次校验**（L4 已修正为循环 + 重试上限）。
2. **execute_sql 无只读拦截**（L3 已修正为白名单）。
3. **方法命名不一致**：第 5 章 `get_key_column_by_table_id` vs 第 6 章 `get_key_columns_by_table_id`（复数）。统一为第 5 章已实现的 `get_key_column_by_table_id`。
4. **TypedDict 命名拼写错误**：文档 `TableInfoStata`/`MetricInfoStata`/`DateInfoStata`/`DBInfoStata` 的 "Stata" 应为 "State"。统一命名为 `TableInfoState` 等。
5. **prompt_loader 位置矛盾**：目录规划写根目录 `prompt/`，但代码 `Path(__file__).parents[2] / "prompts"` 暗示在 `app/prompt/`。裁定：放 `app/prompt/prompt_loader.py`（`parents[2]` 恰好指向项目根，`prompts/` 在根目录，与现有骨架一致）。
6. **多处笔误**：`colun_info_qdrant`（应为 column）、`app/repository`（单数，应为 repositories）、`value_qdrant_repository`（应为 value_es_repository）等。

## 一个需要你拍板的点

**LLM API key**：`generate_sql` / `correct_sql` / 三个召回节点都依赖 DeepSeek 调用。集成测试（T16）若 `app_config.yaml` 里的 `api_key` 是占位符，LLM 节点会失败。请在 Apply 前确认：是否已配置真实 key？若未配置，我会在 T16 测试阶段用「真实调用」或「mock LLM」二选一（待你决定）。
