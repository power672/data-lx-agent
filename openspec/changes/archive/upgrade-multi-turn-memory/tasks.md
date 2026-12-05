# Tasks: 升级二 · 多轮对话记忆（MemorySaver）（已归档）

> 本文档为事后补写的任务记录，记录当时实际执行的重构步骤。

## 后端改造 checklist

- [x] 改 `app/agent/state.py`：`DataAgentState` 加 `chat_history: list[dict]` 字段 + `format_chat_history()` 函数
- [x] 改 `app/agent/graph.py`：引入 `MemorySaver`，`graph_builder.compile(checkpointer=MemorySaver())`
- [x] 改 `app/api/schemas/query_schema.py`：`QuerySchema` 加 `thread_id: str`
- [x] 改 `app/services/query_service.py`：`query(query, thread_id)` + `_load_chat_history()` 捞历史（`graph.aget_state`，保留 5 轮）+ `astream(config={"configurable": {"thread_id": ...}})`
- [x] 改 `app/api/routers/query_router.py`：传 `query.thread_id`
- [x] 改 `app/agent/nodes/generate_sql.py`：读 `state["chat_history"]` 注入 prompt
- [x] 改 `app/agent/nodes/correct_sql.py`：同上
- [x] 改 `prompts/generate_sql.prompt` / `correct_sql.prompt`：加 `{chat_history}` 变量

## 前端改造 checklist（test_client.html）

- [x] 页面加载时 `const threadId = crypto.randomUUID()`
- [x] POST body 带 `thread_id: threadId`

## 验证 checklist

- [x] 第一轮「西南总收入」→ WHERE 西南 = 1998.0
- [x] 第二轮「那华东呢」→ WHERE 华东 = 299.0（指代消解成功）
- [x] 不同 thread_id 互不干扰
