## MODIFIED Requirements

### Requirement: 多轮对话契约（thread_id）
多轮对话 SHALL 按 `thread_id` 隔离，同一 id 共享历史、不同 id 互不干扰。

- `thread_id` 唯一标识一个会话，图运行时 state 由 LangGraph MemorySaver 按 thread_id 保存（进程内、不落库）。
- **`chat_history` 的唯一来源是 MySQL `chat` 库的最近 5 轮**（见 `conversation-storage` 的读取契约），不再从 `graph.aget_state` 捞取。
- 同一 thread_id 的多次请求共享历史（chat_history 注入，最多保留 5 轮）。
- 不同 thread_id 互不干扰。

#### Scenario: 同 id 共享历史
- **WHEN** 同一 `thread_id` 连续发起多次请求
- **THEN** 共享 chat_history，最多保留 5 轮

#### Scenario: 不同 id 隔离
- **WHEN** 两个不同 `thread_id` 的并发请求
- **THEN** 各自 state 与历史互不干扰

#### Scenario: 历史不依赖进程内 checkpoint
- **GIVEN** 服务重启，MemorySaver 中的 state 已丢失
- **WHEN** 同一 `thread_id` 再发一轮请求
- **THEN** 仍能从 MySQL `chat` 库读出最近 5 轮历史，多轮行为不变
