# T16 · 图组装 + 集成测试

## 目标

组装 LangGraph 状态机（含条件分支 + 循环重试），并用 Mock LLM 验证状态流转。

## 交付物

### 1. `app/agent/graph.py`

```python
graph_builder = StateGraph(state_schema=DataAgentState, context_schema=DataAgentContext)
# 添加 12 节点
# 边：START→extract_keywords→三路 recall→merge→{filter_metric,filter_table}→add_extra_context→generate_sql→validate_sql
# 条件分支（修正 L4）：
def decide_next_node(state):
    if state["error"] is None:
        return "execute_sql"
    if state.get("retry_count", 0) >= 3:
        return END          # 达到重试上限，终止
    return "correct_sql"
graph_builder.add_conditional_edges("validate_sql", decide_next_node, {...})
graph_builder.add_edge("correct_sql", "validate_sql")   # 修正：循环回校验，而非直接 execute
graph_builder.add_edge("execute_sql", END)
graph = graph_builder.compile()
```

### 2. 集成测试脚本（Mock LLM 方案）

- 用 `FakeListChatModel` / `GenericFakeChatModel` 注入 `DataAgentContext["llm"]`
- 验证：
  1. 图能编译
  2. 状态流转（stage 进度顺序）
  3. 三路并行召回
  4. **L4 重试上限：连续校验失败 3 次必须停止**（Fake LLM 始终返回错误 SQL）

## 验收标准

- [ ] 图 `compile()` 成功
- [ ] 条件分支按 `error` + `retry_count` 正确流转
- [ ] 连续失败 3 次后停止（不卡死、不无限循环）
- [ ] `stream_mode="custom"` 输出 stage 进度 + result
- [ ] Mock LLM 全程无真实 DeepSeek 调用
