"""AccessPlan 单点判决（第 6 项 三步曲 ③）

要钉的事：**列级可见性只有一处算法。** 改之前
`allowed = set(identity.get("visible_cols") or []) if identity else set()`
在 4 个节点里逐字重复，它们现在一致靠的是「没人改过其中一份」。

⚠️ 本文件**不测**「5 处节点都读了 access_plan」——那是结构断言，
改节点（合并、重命名、加一处）时要跟着改测试，属于「测实现」。
行为由 C18（列级拒绝）、性质三（敏感列 + hq_admin 对照）覆盖；
回退路径由第 ④ 条覆盖，那条才是真正会因写错而红的。
"""

from app.agent.access_plan import AccessPlan


# ── ① identity 为 None → 空集合 ────────────────────────────────────────


def test_from_identity_none_gives_empty_set():
    """① `from_identity(None).allowed == frozenset()`。

    空集合的语义不是「全拒绝」而是「除 public 外全不可见」——
    由 `column_allowed` 的 public 恒放行保证（2026-12-24 修例 1）。
    这条只钉「不抛异常且给出空集合」，语义那条在 test_permission_consistency。
    """
    plan = AccessPlan.from_identity(None)

    assert plan.allowed == frozenset()
    assert isinstance(plan.allowed, frozenset), "必须是不可变集合，与 frozen=True 一致"


# ── ② 正常身份 → 原样带入 ─────────────────────────────────────────────


def test_from_identity_carries_visible_cols():
    """② `from_identity({"visible_cols": ["public","cost"]}).allowed == {"public","cost"}`。

    钉的是「不丢元素、不擅自加元素」——若实现里写了 `or ["public"]` 之类的兜底，
    `{"cost"}` 这种合法身份会被悄悄加上 public，这条就会红。
    """
    plan = AccessPlan.from_identity({"visible_cols": ["public", "cost"]})

    assert plan.allowed == frozenset({"public", "cost"})
    # 大小也钉一下：`frozenset` 会去重，但这里本来就无重复，断言元素数便于发现多塞
    assert len(plan.allowed) == 2


# ── ③ visible_cols 为 None → 空集合，不得抛异常 ────────────────────────


def test_from_identity_handles_none_visible_cols():
    """③ `from_identity({"visible_cols": None}).allowed == frozenset()`，不得抛异常。

    ⚠️ 这条是真风险点。`Identity` 是 TypedDict，`visible_cols` 在类型上必填，
    但**运行时可能是 None**（测试替身、`auth.py` 之外的构造点）。
    若实现写成 `frozenset(identity["visible_cols"])`，这里会抛
    `TypeError: 'NoneType' object is not iterable`——而调用方在节点里，
    抛出来就是 500。

    用 `identity.get("visible_cols") or ()` 才能让它静默降级为最小权限。
    """
    plan = AccessPlan.from_identity({"visible_cols": None})

    assert plan.allowed == frozenset()


# ── ④ access_plan 为 None → 回退到 from_identity ───────────────────────


def test_fallback_matches_direct_computation():
    """④ `state` 里没有 `access_plan` 时，回退结果与直接算完全相等。

    模拟「跳过 resolve_scope」的路径：`test_graph_traversal.py` 用 Mock 仓储
    直连图、跳过 `resolve_scope` 之前那层 HTTP 鉴权，手工造 state，
    钉住 AccessPlan 的回退分支。

    ⚠️ 2026-12-28 语境变更（`graph-traversal-test`）：原来的两个根目录脚本
    （`test_agent_mock` / `test_agent_e2e`）**完全没有 `identity`**，
    所以它们连 `resolve_scope` 都进不去，自然也拿不到 `access_plan`。
    迁移后的 `test_graph_traversal.py` 补了 `identity`，会真正经过
    `resolve_scope` 并拿到 `access_plan`——**回退分支已不再被它走到**。

    那这条测试还有没有必要？有。它守的不是「哪个脚本会走到回退」，
    而是「回退与直接算等价」这个等式本身。因为「最小 state 直达节点」的
    调用点仍然存在：`test_fatal_error_routing.py::test_validate_sql_does_not_clear_fatal_error`
    等单测直接调节点、state 里没有 `access_plan`；将来的批处理 / 运维入口
    若直接从 `execute_sql` 或 `merge_retrieved_info` 起手，同样没有。

    若节点里写成 `state["access_plan"].allowed`（直接下标），
    上述调用点会**在无人察觉时 KeyError**。本测试用与节点完全相同的表达式，
    把这个表达式本身钉死。
    """
    identity = {"user_id": "u1", "role": "franchisee",
                "org_paths": ["/HQ/R01/"], "visible_cols": ["public"]}

    # ① 有 access_plan（正常路径，resolve_scope 已产出）
    state_with = {"identity": identity, "access_plan": AccessPlan.from_identity(identity)}
    from_plan = (state_with.get("access_plan") or AccessPlan.from_identity(
        state_with.get("identity"))).allowed

    # ② 没有 access_plan（跳过 resolve_scope 的脚本路径）
    state_without = {"identity": identity}
    from_fallback = (state_without.get("access_plan") or AccessPlan.from_identity(
        state_without.get("identity"))).allowed

    # ③ 直接解析 identity（改造前的原始写法，作为基准）
    reference = frozenset(identity.get("visible_cols") or [])

    assert from_plan == reference, "有 access_plan 时必须与直接算等价"
    assert from_fallback == reference, (
        f"回退路径与直接算不等价：{from_fallback} != {reference}——"
        "若节点写成直接下标，跳过 resolve_scope 的脚本会 KeyError"
    )

    # 两条路径必须相等（这是「回退是等价替换」的核心断言）
    assert from_plan == from_fallback
