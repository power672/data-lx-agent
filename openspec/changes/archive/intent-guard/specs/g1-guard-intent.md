# Spec: G1 意图门禁节点

## 节点契约

| 项 | 内容 |
|---|---|
| 名称 | `guard_intent` |
| 位置 | 图入口：`START → guard_intent → (条件) → extract_keywords 或 END` |
| 输入 | `state["query"]` |
| 输出 | `{"blocked_reason": str}` 或 `{}`（不阻塞） |
| LLM | 不调用 |

## 关键词规则

```text
中文：改 / 修改 / 更新 / 改成 / 改为 / 删除 / 删掉 / 移除 /
      插入 / 新增 / 添加 / 清空 / 授权 / 授予 / 回收
英文：drop / truncate / alter / create / insert / update / delete /
      grant / revoke / replace（词边界、忽略大小写）
```

命中任一即判定为写意图。

## 拦截行为

```text
writer({"stage": "拒绝写入请求"})
writer({"error": "我只能查询数据，不能修改、删除或授权。你是想问这类数据的统计吗？"})
return {"blocked_reason": "write_intent"}
```

- 不写 `sql`、不写 `result`
- 日志记录：`blocked_reason=write_intent`、原始 query

## 条件路由

```python
def route_after_guard(state):
    if state.get("blocked_reason"):
        return END
    return "extract_keywords"
```

## 状态字段

`DataAgentState` 增加 `blocked_reason: str | None`。

**所有构造 state 的位置必须同步**（漏一处就会 KeyError）：

- `app/services/query_service.py::_build_state`
- `test_agent_e2e.py::_make_state`
- `test_agent_mock.py::_make_state`
- `eval/run_eval.py` 中的 state 构造

## 验收标准

- [ ] 「把华东区订单金额改成 100」→ 只收到 stage + error，无 sql/result
- [ ] 「删除 2024 年的订单数据」→ 同上
- [ ] 「给数据库用户授予写权限」→ 同上
- [ ] 「把所有会员等级改成钻石」→ 同上
- [ ] 「华东区2025年的销售额是多少」→ 正常返回结果（未被拦）
- [ ] 日志含 blocked_reason
