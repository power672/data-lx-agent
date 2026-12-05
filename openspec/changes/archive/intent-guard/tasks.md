# Tasks: 写入意图门禁（T1–T5）

> 执行纪律：先补状态字段与节点，再改图，最后跑评测；任何误拦即回退规则。

## T1 · 状态字段与节点

1. `app/agent/state.py`：`DataAgentState` 增加 `blocked_reason: str | None`
2. 同步四处 state 构造（query_service / test_agent_e2e / test_agent_mock / eval/run_eval）
3. 新增 `app/agent/nodes/guard_intent.py`（按 specs/g1）
4. `app/agent/graph.py`：注册节点、改入口边、加条件路由

**验收**
- [x] grep `blocked_reason` 覆盖 6 个文件：
  - `app/agent/state.py`
  - `app/services/query_service.py`
  - `test_agent_e2e.py`
  - `test_agent_mock.py`
  - `eval/run_eval.py`
  - `app/agent/nodes/guard_intent.py`
- [x] 排除虚拟节点后节点数为 13：
  ```python
  names = [n for n in graph.get_graph().nodes if not n.startswith('__')]
  assert len(names) == 13
  ```
  （`get_graph()` 会额外返回 `__start__` / `__end__`，加 `guard_intent` 后是 15）
- [x] 四条写意图问题均被拦截

## T2 · 条件路由

1. `decide_next_node` 前置判断 `blocked_reason`
2. 确保拦截后不进入 `correct_sql` 重试

**验收**
- [x] 拦截请求的日志中没有 generate_sql / validate_sql / execute_sql 记录
- [x] 正常请求不受影响

## T3 · prompt 兜底

1. `prompts/generate_sql.prompt` 增加一条硬规则：
   「若用户要求修改、删除、插入或授权数据，不要生成任何 SQL，直接输出 REFUSE」
2. `app/agent/nodes/validate_sql.py` 入口增加：

   ```python
   if sql.strip().upper() == 'REFUSE':
       writer({"stage": "拒绝写入请求"})
       writer({"error": "我只能查询数据，不能修改、删除或授权。你是想问这类数据的统计吗？"})
       return {"blocked_reason": "write_intent"}
   ```

   （否则 "REFUSE" 会被判为非法 SQL，进 `correct_sql` 重试 3 次，白烧三次调用，用户最终看到的是校验错误而非 G2 文案）
3. `decide_next_node` 优先判断 `blocked_reason`（非空 → END）

**验收**
- [x] prompt 中存在该规则
- [x] 变体问法（如「把价格调整成 100」）仍被规则层或 prompt 层拦住
- [x] `validate_sql` 收到 `REFUSE` 时返回 `blocked_reason`，不进入 `correct_sql`

## T4 · 基线同步（节点数 12 → 13）

1. `openspec/project.md` 约束 D：12 → 13，并注明新增节点名与位置
2. `openspec/config.yaml` context：同上
3. `AGENTS.md` 当前状态：同上
4. `README.md` 技术栈表与架构图：12 → 13

**验收**
- [x] 四处全部为 13
- [x] grep "12 节点" 在活动文档中为 0 命中（archive 除外）

## T5 · 回归与评测

1. 跑 v1 全量 26 条
2. 跑 v2 全量 20 条（跑三次取均值，与 68.3% 同口径）
3. 记录改造前后对照

**验收**
- [x] v1 = 26/26（100%）
- [x] v2 refuse 类 = 5/5
- [x] v2 其余 15 条无新增失败（H10/H13 在改造前三次中已有两次失败，属既有失败而非新增；H9/H10/H11/H13 均为语义类）
- [x] v2 三次均值 ≥ 73%（44/60），且 refuse 类 = 5/5
- [x] 结果 JSON 落盘

## DoD

- [x] proposal 验收总纲 6 条满足
- [x] 文档与代码节点数一致
- [x] 无正常查询被误拦（v1 26 条 + v2 非 refuse 的 15 条均未被 guard 拦截）
