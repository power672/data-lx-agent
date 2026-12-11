"""行级辖域注入单测（inject_scope，M1b-1）

覆盖：单层 / 子查询 / CTE / 已有 org 条件 / 大集合切换 / store_ids 为空。
不连库：节点本身只依赖 state 与 stream_writer。
"""

import asyncio

import pytest
from sqlglot import exp

from app.agent.nodes.inject_scope import LITERAL_LIMIT, SCOPE_TABLES, inject_scope


class _FakeWriter:
    def __init__(self):
        self.events = []

    def __call__(self, obj):
        self.events.append(obj)


class _FakeRuntime:
    def __init__(self):
        self.stream_writer = _FakeWriter()
        self.context = {}


def _run(state: dict) -> tuple[dict, _FakeRuntime]:
    runtime = _FakeRuntime()
    result = asyncio.run(inject_scope(state, runtime))
    return result, runtime


def _make_state(sql: str, store_ids=None, scope_paths=None, **overrides) -> dict:
    state = {
        "sql": sql,
        "store_ids": ["S00101", "S00102", "S00103"] if store_ids is None else store_ids,
        "scope_paths": scope_paths if scope_paths is not None else ["/hq/east"],
        "last_injected_hash": None,
    }
    state.update(overrides)
    return state


def test_single_level_injects_predicate():
    """单层查询 → 注入后含 store_id IN (。"""
    sql = "SELECT o.store_id, SUM(o.amount) AS amt FROM fact_order o GROUP BY o.store_id"
    result, _ = _run(_make_state(sql))

    assert "error" not in result
    assert "store_id IN (" in result["sql"]
    assert "S00101" in result["sql"]


def test_subquery_injects_into_inner_select():
    """子查询里的表 → 谓词进入内层 SELECT，最外层不带。"""
    sql = (
        "SELECT t.store_id, t.amt FROM "
        "(SELECT o.store_id, SUM(o.amount) AS amt FROM fact_order o GROUP BY o.store_id) t"
    )
    result, _ = _run(_make_state(sql))

    assert "error" not in result
    ast = exp.Select().from_("x")  # 占位，避免未使用 import
    import sqlglot

    parsed = sqlglot.parse_one(result["sql"], dialect="mysql")
    inner = parsed.find(exp.Subquery)
    assert inner is not None
    # 内层 SELECT 带谓词
    assert "store_id IN (" in inner.this.sql(dialect="mysql")
    # 外层 WHERE 不带
    assert parsed.args.get("where") is None


def test_cte_injects_into_cte_select():
    """CTE 里的表 → 谓词注入到 CTE 的 SELECT。"""
    sql = (
        "WITH base AS (SELECT o.store_id, o.amount FROM fact_order_line o) "
        "SELECT store_id, SUM(amount) AS amt FROM base GROUP BY store_id"
    )
    result, _ = _run(_make_state(sql))

    assert "error" not in result
    import sqlglot

    parsed = sqlglot.parse_one(result["sql"], dialect="mysql")
    cte = parsed.find(exp.CTE)
    assert cte is not None
    assert "store_id IN (" in cte.this.sql(dialect="mysql")


def test_existing_org_condition_anded_not_duplicated():
    """已有 dim_org.path 条件 → AND 叠加，且不重复 JOIN dim_org。"""
    sql = (
        "SELECT SUM(o.amount) AS amt FROM fact_order o "
        "JOIN dim_org g ON o.org_id = g.org_id "
        "WHERE g.path LIKE '/hq/east%'"
    )
    result, _ = _run(_make_state(sql))

    assert "error" not in result
    out = result["sql"]
    # 原有条件仍在
    assert "/hq/east%" in out
    # 新条件以 AND 追加
    assert " AND " in out
    assert "store_id IN (" in out
    # dim_org 只出现一次（不额外 JOIN）
    assert out.count("dim_org") == 1


def test_large_store_set_uses_subquery():
    """store_ids 超过阈值 → 用 IN (SELECT ...) 而非字面量列表。"""
    many = [f"S{i:05d}" for i in range(1, LITERAL_LIMIT + 2)]
    sql = "SELECT SUM(o.amount) AS amt FROM fact_order o"
    result, _ = _run(_make_state(sql, store_ids=many, scope_paths=["/hq/east"]))

    assert "error" not in result
    out = result["sql"]
    assert "IN (SELECT" in out.upper()
    assert "dim_store" in out
    # 不应把 1001 个字面量塞进去
    assert f"'S{LITERAL_LIMIT + 1:05d}'" not in out


def test_empty_store_ids_returns_fatal_error():
    """store_ids 为空 → 返回 fatal_error，且不改 sql。"""
    sql = "SELECT SUM(o.amount) AS amt FROM fact_order o"
    state = _make_state(sql, store_ids=[])
    result, _ = _run(state)

    assert result.get("fatal_error") == "未解析辖域，拒绝生成"
    assert "sql" not in result