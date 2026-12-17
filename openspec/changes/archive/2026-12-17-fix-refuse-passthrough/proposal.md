# Proposal: fix-refuse-passthrough

## Why

2026-12-17 用 `area_cs` 身份在真实页面上问「长沙各门店的销售额是多少」，
返回错误「无法定位需注入的门店维度表，拒绝执行」——而正确文案应是
「我只能查询数据，不能修改、删除或授权」。

**根因是节点顺序**：`generate_sql → inject_scope → validate_sql`。

模型按 prompt 规则主动拒绝时输出字符串 `"REFUSE"`，而 `REFUSE` 的兜底
写在 `validate_sql`（第 40 行），它排在 `inject_scope` 之后。
`inject_scope` 把 `"REFUSE"` 当成 SQL 去解析 → 找不到任何事实表 →
报出误导性的技术错误，把正确的拒绝文案盖掉。

**为什么一直没被发现**：现有 4 条 `refused` 用例都走别的路径
（`guard_intent` / `resolve_org` / `filter_metric` / `execute_sql`），
**没有一条走 `generate_sql` 的 REFUSE**。所以这条兜底从上线起就没被验证过。

`validate_sql` 里那行兜底写得是对的（`if sql.strip().upper() == "REFUSE"`），
它只是**永远轮不到执行**——错误发生在它上游一步。

## What Changes

在 `inject_scope` 开头、`store_ids` 检查之前，加一个 REFUSE 哨兵短路：

```python
if sql.strip().upper() == "REFUSE":
    logger.info("inject_scope：上游为 REFUSE 哨兵，跳过注入")
    return {"sql": sql}
```

原样放行，交给 `validate_sql` 的既有兜底转成 `REFUSE_MESSAGE`（不改那段逻辑）。

**为什么必须放在 `store_ids` 检查之前**：

即使 `store_ids` 为空，「模型主动拒绝」也是更准确的原因，
不该报「未解析辖域」。顺序错了会得到另一种错文案——
问题从「技术错误」变成「权限错误」，仍然不是用户该看到的那句话。

这一条由测试③ 锁住（`test_refuse_wins_over_missing_store_ids`）。

## 不改什么

- 不动 `validate_sql` 的兜底逻辑（它本来就是对的）
- 不动 `guard_intent` 的 `REFUSE_MESSAGE`
- 不动任何其它节点
- 不改基线：`generate_sql` 输出 REFUSE 这件事在 prompt 规则里已有约定，
  `validate_sql` 的兜底注释也写着「generate_sql 按 prompt 规则输出 REFUSE 时」，
  契约层面本来就一致；不一致的是实现路径

## Impact

- `data-lx-agent/app/agent/nodes/inject_scope.py`：+6 行
- `data-lx-agent/tests/test_inject_scope_refuse.py`：新建，3 条
- 单测 164 → 167
- 行为变化仅在「上游 SQL 恰为 REFUSE」这一种输入上，其余路径零影响
