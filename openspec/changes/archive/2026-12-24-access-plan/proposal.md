## 说明

本变更的代码与测试先于档案落地（2026-12-24）。补建档案为可追溯。

因此本文档是**补记体**，不是「打算做什么」而是「已经做了什么、为什么这么做、
哪些地方判断错了」。所有数字都是实测值。

## Why

列级可见性的判据允许集合被复制了 4 遍：

```python
allowed = set(identity.get("visible_cols") or []) if identity else set()
```

分布在 `recall_column` / `recall_value` / `merge_retrieved_info` / `execute_sql`。

它们现在恰好一致，靠的是「没人改过其中一份」——谁改一处，其余三处不知道。
这不是「少写几遍」的问题，是「同源但不同步」的隐患。

补一个实测依据：`execute_sql` 的第 2 段（`scope_notice` 后裁剪）**不是第 5 处独立构造**，
它与 1c 共用同一个局部变量：

```
56: allowed = (...)
58: denied_refs = [c for c in used if not column_allowed(c, allowed)]   ← 1c 引用即拒
72: denied = denied_output_columns(sql, result, allowed)                ← 2 静默裁剪
```

所以严格说是 **4 处构造、5 个判决点**。这个区别在「改成读 AccessPlan」时很重要：
4 处构造要改，5 个判决点的处置方式一处都不能动。

## What Changes

- 新增 `app/agent/access_plan.py`：`frozen` dataclass，**只有一个字段**
  `allowed: frozenset[str]`，`from_identity()` 类方法
- `state.py` 加 `access_plan: NotRequired[Optional[AccessPlan]]`
- `query_service._build_state` 加 `access_plan=None`
- `resolve_scope` 成功分支产出 AccessPlan；**失败分支不产出**——
  `None` 让「未经 resolve_scope」与「判定为无权限」可区分
- 5 处列判断各换一行（**签名一个都没变**）：

  ```python
  allowed = (state.get("access_plan") or AccessPlan.from_identity(state.get("identity"))).allowed
  ```

  回退分支（`or` 之后那半）是刻意的，不是防御性冗余：`test_agent_mock` /
  `test_agent_e2e` 两个根目录脚本不经 `resolve_scope`，拿不到 `access_plan`。
  写成 `state["access_plan"]` 会让它们 `KeyError`（已反证，见 3.3）。
- `graph-manifest.yaml` 补 6 处 `reads`/`writes`（**人工核对，无探针**）
  - `resolve_scope.writes` 加 `access_plan`
  - `recall_column` / `recall_value` / `execute_sql` 的 `reads` 加 `identity, access_plan`
  - `merge_retrieved_info.reads` 补 `identity, access_plan`
  - `filter_metric.reads` 补 `identity`（它读 `role`，原先也没声明）
  - 顺手修正 `resolve_scope.invariants` 里已过期的一条：
    原写 `缓存 key = (role, sorted(org_paths))`，2026-12-24 上一变更已去掉 `role`

## 明确不做（各自都会放大风险）

- `denied_columns`（要可变化，破坏 `frozen=True`；而且它**填不出来**——
  建 AccessPlan 时还不知道问句涉及哪些列，要等 `recall_column`）
- 指标白名单（输入成熟时间不同：要等 `recall_metric` + LLM 过滤）
- 行范围（`store_ids` 已是单一来源，再包一层只是换名字，不消除重复）
- 改任何一处签名

## 保留的差异（不要抹平）

①②③⑤ 是「静默剔除」（用户无感知，列不进 prompt 或结果被裁）；
④（`execute_sql` 1c）是「引用即拒」，抛异常、连列存在性都不泄露。

这是两种安全策略，不是同一件事的两种写法。抹平会让 C18 的文案与行为一起变。

## 快照前提（必须写进 code docstring 与本文档两处）

identity 在整条链路里只在 `query_service._build_state` 写入一次，
之后只读。因此 AccessPlan 与「各节点各自现算」完全等价。

实测证据（2026-12-24）：

```
$ grep -rn "identity=identity|'identity':|\"identity\":" app/ --include=*.py
app/services/query_service.py:153:  identity=identity,   ← 唯一写入点
```

其余全部是 `state.get("identity")` 读取，节点返回值里从未出现 `"identity"` 键。

⚠️ **失效条件**：若将来实现「会话中途换身份」（hq 代看 / 身份提升 / token 续期重签），
这个前提会破，AccessPlan 会变成会漂移的快照，届时必须改成每次重建。

## 风险评估

1. **回退分支写错 = 两个脚本静默坏掉**。已反证（3.3），并加测试 ④ 钉住。
2. **`visible_cols` 为 `None` 时直接下标会抛 `TypeError`**，且发生在节点内 = 500。
   已反证（3.2），实现用 `.get(...) or ()` 静默降级为最小权限。
3. **manifest 的 reads/writes 无探针**。`check_graph_manifest` 只比对节点名集合，
   内容字段一个都不看（`roadmap/11:142` 已记「已发生 2 次」）。
   本次 6 处改动**没有探针能证明补对了**，靠人工 `grep` 逐条核对。

## 已知局限

- 判决仍分散在 5 处：本变更只统一了「依据」，没统一「处置」。
  `filter_metric` 的指标判决（读 `role`、查 DB `visible_roles`）完全不在本结构内。
- `test_agent_mock.py` 仍失败（既有缺陷，非本变更回归，见 tasks 4.5）：
  它的 `_make_state` 缺 `identity`，`resolve_scope` 直接 `fatal_error`。
  本变更**没有**修它，因为它不在任务范围内，且修它要给这个脚本补假身份 + 假仓储。
- `denied_columns` 的信息仍然丢失：召回层剔除只写 `logger`，`state` 里没有对应字段
  （指标侧有 `dropped_metrics`，列侧没有——这个不对称仍在）。
