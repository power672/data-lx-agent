# Proposal: 升级二 · 多轮对话记忆（MemorySaver）

## Why

当前系统是「无状态」的：每轮查询彼此独立。用户问「西南地区的旅游总收入是多少？」得到答案后，追问「那华东呢？」，大模型无法理解「华东」指代上一轮的地区维度，会生成错误或空泛的 SQL。需要引入多轮对话记忆，让系统结合上下文理解指代、省略等自然语言现象。

## What

引入 LangGraph 的 MemorySaver 做 checkpointer，以 thread_id 区分会话，在生成 SQL 时注入历史对话（上一轮的 query + sql）。

## chat_history 注入方案（核心设计）

### 思路

利用 MemorySaver 持久化每轮执行后的最终 state（含 query / sql），在 **QueryService 层**通过 `graph.aget_state()` 捞取历史，累积成 `chat_history` 注入到本轮 input state，节点从 state 读取后拼进 Prompt。

### 具体流程

1. **State 扩展**：`DataAgentState` 加 `chat_history: list[dict]`，每项 `{"query": str, "sql": str}`。
2. **图编译**：`graph.compile(checkpointer=MemorySaver())`。
3. **QueryService 每轮**：
   ```python
   config = {"configurable": {"thread_id": thread_id}}
   snapshot = await graph.aget_state(config)          # 捞上一轮最终 state
   prev = snapshot.values or {}
   chat_history = list(prev.get("chat_history", []))
   if prev.get("query") and prev.get("sql"):
       chat_history.append({"query": prev["query"], "sql": prev["sql"]})
   chat_history = chat_history[-5:]                   # 仅保留最近 5 轮，控制 prompt 长度
   ```
   把 `chat_history` 注入 input state，并 `astream(config=config)`。
4. **节点读取**：`generate_sql` / `correct_sql` 节点读 `state["chat_history"]`，序列化为文本（YAML 或简明格式），注入 Prompt 的 `{chat_history}` 变量。
5. **Prompt**：`generate_sql.prompt` 增加 `{chat_history}` 变量（含历史对话说明）。

### 为什么在 QueryService 层捞历史（而非节点内）

LangGraph 节点签名 `(state, runtime)` 中，`runtime` 提供 `context`（静态依赖）、`store`（BaseStore 跨线程 KV）、`stream_writer`，但**不直接暴露 checkpointer**。因此历史获取放在节点外（QueryService 层）用 `graph.aget_state()` 完成，最简洁、可测。节点只需从 `state["chat_history"]` 读取。

## 改动点

### 后端

1. `app/agent/state.py`：`DataAgentState` 加 `chat_history: list[dict]`。
2. `app/agent/graph.py`：`from langgraph.checkpoint.memory import MemorySaver`，`graph_builder.compile(checkpointer=MemorySaver())`。
3. `app/api/schemas/query_schema.py`：`QuerySchema` 加 `thread_id: str`（前端生成 UUID）。
4. `app/services/query_service.py`：`query(self, query, thread_id)` 方法，捞历史 + 传 config。
5. `app/api/routers/query_router.py`：传 `query.thread_id` 给 service。
6. `app/agent/nodes/generate_sql.py` / `correct_sql.py`：读 `state["chat_history"]` 拼 Prompt。
7. `prompts/generate_sql.prompt` / `correct_sql.prompt`：加 `{chat_history}` 变量。

### 前端（test_client.html）

1. 页面加载时 `const threadId = crypto.randomUUID()`。
2. POST body 带 `thread_id: threadId`。

## 约束

- **线程隔离**：thread_id 必须唯一（前端 `crypto.randomUUID()`），不同会话互不串扰。
- **历史长度控制**：chat_history 仅保留最近 5 轮，防止 prompt 无限膨胀、token 超限。
- **Prompt 契约**：`{chat_history}` 变量为可选——首轮（无历史）时注入空提示，不影响现有单轮行为。
- **防 XSS / 注入**：历史 sql 注入 prompt 时仅作为参考文本，不影响 SQL 白名单校验（execute_sql 仍严格拦截）。

## 验收标准

- [ ] graph 编译注入 MemorySaver，不报错
- [ ] 首轮查询正常（chat_history 为空，行为不变）
- [ ] 第二轮追问「那华东呢？」能结合上轮 query+sql 生成正确 SQL（WHERE region_name='华东'）
- [ ] 不同 thread_id 会话互不干扰
- [ ] 前端 thread_id 随每次请求携带
- [ ] 历史最多保留 5 轮
