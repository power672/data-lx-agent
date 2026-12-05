# Spec: 多轮对话记忆（升级二 · MemorySaver）

## 目标

引入 LangGraph MemorySaver 做 checkpointer，以 thread_id 区分会话，在生成 SQL 时注入历史对话，实现指代消解（如追问「那华东呢」）。

## 数据契约

### API 字段变更

`POST /api/query` 请求体 `QuerySchema` 新增字段：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | `string` | 是 | 用户问题 |
| `thread_id` | `string` | 是 | 会话标识，前端 `crypto.randomUUID()` 生成，同一会话多轮共享 |

### 图状态字段变更

`DataAgentState` 新增：

```python
chat_history: list[dict]  # 每项 {"query": str, "sql": str}
```

### chat_history 注入契约

- **捞取时机**：QueryService 每轮调用前，`graph.aget_state({"configurable": {"thread_id": ...}})` 捞上一轮最终 state。
- **累积规则**：`chat_history = 上轮chat_history + [上轮query+sql]`，**仅保留最近 5 轮**（`[-5:]`）。
- **注入方式**：注入到 input state 的 `chat_history` 字段；generate_sql / correct_sql 节点读 `state["chat_history"]`，用 `format_chat_history()` 序列化后拼入 Prompt 的 `{chat_history}` 变量。
- **首轮兼容**：无历史时注入「（无历史对话...）」占位，不影响单轮行为。
- **容错**：`_load_chat_history` 有 try/except，捞取失败降级为空历史（按单轮处理）。

### checkpointer 契约

- `graph_builder.compile(checkpointer=MemorySaver())`，MemorySaver 为进程内内存存储。
- 每次调用 `astream(config={"configurable": {"thread_id": thread_id}})` 需显式传入 thread_id。

## 验收标准

- [ ] graph 编译注入 MemorySaver，不报错
- [ ] 首轮查询正常（chat_history 空，行为不变）
- [ ] 第二轮追问「那华东呢」结合上轮 query+sql 生成正确 SQL（WHERE '华东'）
- [ ] 不同 thread_id 会话互不干扰
- [ ] 前端 thread_id 随每次请求携带
- [ ] 历史最多保留 5 轮
