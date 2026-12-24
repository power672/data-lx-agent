"""列级可见性单测（M1b-2）

判据是「列敏感级别 ∈ 身份允许集合」的属性求交，不再有角色映射。
覆盖：未登记列→public / 空集合默认拒绝 / franchisee 裁 cost 留 public /
别名仍被血缘抓住 / scope_notice 帧序 / 不推空帧。
"""

import asyncio

from app.agent.nodes.execute_sql import execute_sql
from app.agent.scope_columns import (
    COLUMN_SENSITIVITY,
    PUBLIC,
    column_allowed,
    column_sensitivity,
    denied_output_columns,
    referenced_source_columns,
    drop_invisible_columns,
    trim_by_output_columns,
)


class _FakeWriter:
    def __init__(self):
        self.events = []

    def __call__(self, obj):
        self.events.append(obj)

    def keys_in_order(self):
        """按推送顺序取每个事件的键名，用于验证帧先后。"""
        order = []
        for e in self.events:
            if not isinstance(e, dict):
                continue
            if "scope_notice" in e:
                order.append("scope_notice")
            elif "result" in e:
                order.append("result")
            elif "stage" in e:
                order.append("stage")
        return order


class _FakeRuntime:
    def __init__(self, context=None):
        self.stream_writer = _FakeWriter()
        self.context = context or {}


class _FakeDwRepo:
    """假 dw 仓储：execute_sql 返回固定结果集。"""

    def __init__(self, rows):
        self._rows = rows

    async def execute_sql(self, _sql):
        return self._rows


_ROWS_WITH_COST = [
    {"store_id": "S00044", "sales": 1000, "cost": 600},
    {"store_id": "S00045", "sales": 2000, "cost": 1200},
]
_ROWS_CLEAN = [{"store_id": "S00044", "sales": 1000}]

_ALL = {"public", "cost"}
_PUBLIC_ONLY = {"public"}
_NONE: set[str] = set()


# ============ 属性求交基础（A1） ============

def test_unknown_column_is_public():
    """未登记的列 → public（不因未登记就被误裁）。"""
    assert column_sensitivity("gmv") == PUBLIC
    assert column_sensitivity("dws_store_day.gmv") == PUBLIC
    assert column_sensitivity("some_new_col") == PUBLIC
    assert column_sensitivity("") == PUBLIC
    assert column_allowed("gmv", _PUBLIC_ONLY) is True


def test_registered_columns_are_cost():
    """已登记的敏感列 → cost；table.column 与裸名两种写法都认。"""
    assert column_sensitivity("cost") == "cost"
    assert column_sensitivity("dws_store_day.cost") == "cost"
    assert column_sensitivity("cost_price") == "cost"
    assert column_sensitivity("dim_product.cost_price") == "cost"
    assert COLUMN_SENSITIVITY == {"cost": "cost", "cost_price": "cost"}


def test_empty_allowed_still_allows_public():
    """allowed=set() → public 列仍可见，敏感列必裁（2026-12-24 改）。

    这条原先断言 `column_allowed("gmv", _NONE) is False`（即空集合连 public 都拒），
    但那是**把 bug 当规格**钉住了：本模块 docstring 写的是「身份集合为空 →
    除 public 外全部不可见」，`auth.py:105` 的注释也在担心「空集合会让所有列
    都不可见（含 public），语义错乱」——两处描述都与旧行为相反。

    旧行为还有个更实际的问题：同一件事「没有额外授权」，指标侧
    （`filter_metric.visible_to_role`）放行、列侧全拒绝，两个默认方向相反。

    改后 `allowed=set()` 与 `allowed={"public"}` 语义统一为「只能看 public」。
    """
    assert column_allowed("cost", _NONE) is False
    assert column_allowed("gmv", _NONE) is True

    # 裁剪行为不变：敏感列仍被删，public 列留下
    rows, trimmed = drop_invisible_columns(_ROWS_WITH_COST, _NONE)
    assert trimmed == ["cost"]
    assert all("cost" not in r for r in rows)
    assert [r["sales"] for r in rows] == [1000, 2000]


def test_franchisee_denies_cost_allows_public():
    """franchisee（allowed={public}）→ cost 裁、gmv 留。"""
    assert column_allowed("cost", _PUBLIC_ONLY) is False
    assert column_allowed("gmv", _PUBLIC_ONLY) is True

    rows, trimmed = drop_invisible_columns(_ROWS_WITH_COST, _PUBLIC_ONLY)
    assert trimmed == ["cost"]
    assert all("cost" not in r for r in rows)
    assert [r["sales"] for r in rows] == [1000, 2000]


def test_hq_allowed_cost_not_trimmed():
    """hq（allowed={public,cost}）→ 什么都不裁。"""
    rows, trimmed = drop_invisible_columns(_ROWS_WITH_COST, _ALL)
    assert rows == _ROWS_WITH_COST
    assert trimmed == []


def test_trim_by_output_columns_reports_actual_only():
    """只报结果里真实存在的列：要裁两个但结果只有 cost → 只报 cost。"""
    rows, trimmed = trim_by_output_columns(_ROWS_WITH_COST, {"cost", "cost_price"})
    assert trimmed == ["cost"]
    assert all("cost" not in r for r in rows)


def test_star_no_longer_wildcards():
    """`*` 不再是通配：allowed={"*"} 时 cost 仍不可见（"cost" not in {"*"}）。

    这条守的是 fail-closed：通配等于默认放行，与安全开关默认关的原则冲突。

    ⚠️ 2026-12-24 改：public 列在 {"*"} 下的断言从 False 改为 True。
    原断言 `column_allowed("gmv", {"*"}) is False` 的依据是「"public" 不在 {"*"} 里」，
    但 public 现在恒放行（见 column_allowed docstring），与是否出现在 allowed 无关。
    要守的性质没变——**cost 在 {"*"} 下仍被拒**，这才是「通配不等于放行」的关键。
    public 列放行不构成越权：它本来就没有敏感级别。
    """
    assert column_allowed("cost", {"*"}) is False
    assert column_allowed("cost_price", {"*"}) is False
    # public 列恒可见（与 allowed 里有什么无关）
    assert column_allowed("gmv", {"*"}) is True

    rows, trimmed = drop_invisible_columns(_ROWS_WITH_COST, {"*"})
    assert trimmed == ["cost"]
    assert all("cost" not in r for r in rows)


# ============ 别名绕过（实测发现，回归保护） ============

_ALIASED_SQL = (
    "SELECT s.store_id, SUM(f.cost) AS total_cost FROM dws_store_day f "
    "JOIN dim_store s ON f.store_id = s.store_id GROUP BY s.store_id"
)
_ROWS_ALIASED = [
    {"store_id": "S00062", "total_cost": 172066.00},
    {"store_id": "S00063", "total_cost": 216035.94},
]
# `SELECT *` 场景下的结果行：键即真实列名（cost），用来验「* 兜底能裁到敏感键」
_ROWS_ALIASED_AS_STAR = [
    {"store_id": "S00062", "cost": 172066.00, "gmv": 300000},
    {"store_id": "S00063", "cost": 216035.94, "gmv": 400000},
]


def test_alias_still_caught_by_lineage():
    """`SUM(cost) AS total_cost`：结果键是 total_cost，按名匹配会漏，血缘仍抓住。"""
    denied = denied_output_columns(_ALIASED_SQL, _ROWS_ALIASED, _PUBLIC_ONLY)
    assert denied == ["total_cost"]

    rows, trimmed = trim_by_output_columns(_ROWS_ALIASED, denied)
    assert trimmed == ["total_cost"]
    assert all(set(r) == {"store_id"} for r in rows)


def test_lineage_covers_plain_expression_without_alias():
    """无别名的 SUM(cost)：输出名取列名 cost，仍能抓到。"""
    sql = "SELECT store_id, SUM(cost) FROM dws_store_day GROUP BY store_id"
    rows = [{"store_id": "S00062", "cost": 172066.00}]
    assert denied_output_columns(sql, rows, _PUBLIC_ONLY) == ["cost"]


def test_lineage_leaves_public_untouched():
    """引用 public 列的查询 → 血缘为空。"""
    sql = "SELECT store_id, SUM(gmv) AS sales FROM dws_store_day GROUP BY store_id"
    rows = [{"store_id": "S00062", "sales": 100}]
    assert denied_output_columns(sql, rows, _PUBLIC_ONLY) == []


def test_star_fallback_uses_result_keys():
    """SELECT * → 静态不可知，退回结果键名做属性判定。"""
    sql = "SELECT * FROM dws_store_day"
    rows = [{"store_id": "S00062", "cost": 172066.00, "gmv": 300000}]
    assert denied_output_columns(sql, rows, _PUBLIC_ONLY) == ["cost"]


# ============ 节点级：帧顺序 ============

def test_execute_sql_pushes_scope_notice_before_result():
    """`SELECT *` 时静态列不可知 → 靠执行后裁剪，scope_notice 必须早于 result。

    注意：显式列（如 `SELECT cost`）现在由 1c 在执行前直接拒绝，
    走不到这里；只有 `*` 展开的真实列才需要「先裁再提示」这条路径。
    """
    runtime = _FakeRuntime({"dw_mysql_repository": _FakeDwRepo(_ROWS_WITH_COST)})
    state = {
        "sql": "SELECT * FROM dws_store_day",
        "identity": {"user_id": "u-fr-01", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": ["public"]},
    }
    asyncio.run(execute_sql(state, runtime))

    order = runtime.stream_writer.keys_in_order()
    assert order.index("scope_notice") < order.index("result")

    notice = next(e["scope_notice"] for e in runtime.stream_writer.events
                  if isinstance(e, dict) and "scope_notice" in e)
    assert notice["trimmed"] == ["cost"]
    assert "allowed" in notice["reason"]

    result = next(e["result"] for e in runtime.stream_writer.events
                  if isinstance(e, dict) and "result" in e)
    # 删键（键不存在），不是置 NULL
    assert all("cost" not in r for r in result)
    assert all(r.get("sales") is not None for r in result)


def test_execute_sql_no_notice_when_nothing_trimmed():
    """裁不到任何列 → 不推 scope_notice（不推空帧）。"""
    runtime = _FakeRuntime({"dw_mysql_repository": _FakeDwRepo(_ROWS_CLEAN)})
    state = {
        "sql": "SELECT store_id, sales FROM dws_store_day",
        "identity": {"user_id": "u-fr-01", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": ["public"]},
    }
    asyncio.run(execute_sql(state, runtime))

    assert runtime.stream_writer.keys_in_order() == ["stage", "result"]


def test_execute_sql_trims_aliased_cost():
    """`SELECT *` 兜底：结果键里出现敏感键名 → 必须裁掉并推 scope_notice。

    说明：显式投影里的别名绕过由 1c 在执行前直接拒绝
    （见 test_select_invisible_column_rejected）；这条守的是 `*` 展开后
    「只有结果键名可判」的那条路径。
    """
    runtime = _FakeRuntime({"dw_mysql_repository": _FakeDwRepo(_ROWS_ALIASED_AS_STAR)})
    state = {
        "sql": "SELECT * FROM dws_store_day",
        "identity": {"user_id": "u-fr-01", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": ["public"]},
    }
    asyncio.run(execute_sql(state, runtime))

    order = runtime.stream_writer.keys_in_order()
    assert order.index("scope_notice") < order.index("result")
    result = next(e["result"] for e in runtime.stream_writer.events
                  if isinstance(e, dict) and "result" in e)
    assert all("cost" not in r for r in result)
    assert [r["store_id"] for r in result] == ["S00062", "S00063"]


def test_execute_sql_hq_keeps_cost():
    """hq（含 cost 级别）→ 不裁、不推 scope_notice。"""
    runtime = _FakeRuntime({"dw_mysql_repository": _FakeDwRepo(_ROWS_WITH_COST)})
    state = {
        "sql": "SELECT store_id, sales, cost FROM dws_store_day",
        "identity": {"user_id": "u-admin", "role": "hq",
                     "org_paths": ["/HQ/"], "visible_cols": ["public", "cost"]},
    }
    asyncio.run(execute_sql(state, runtime))

    assert runtime.stream_writer.keys_in_order() == ["stage", "result"]
    result = next(e["result"] for e in runtime.stream_writer.events
                  if isinstance(e, dict) and "result" in e)
    assert result == _ROWS_WITH_COST


# ============ 1c 引用不可见列即拒（B1/B2） ============

def _exec(sql, allowed, rows=None):
    """跑一次 execute_sql，返回 (runtime, 是否抛 ValueError)。"""
    runtime = _FakeRuntime({"dw_mysql_repository": _FakeDwRepo(rows or _ROWS_CLEAN)})
    state = {
        "sql": sql,
        "identity": {"user_id": "u-x", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": allowed},
    }
    try:
        asyncio.run(execute_sql(state, runtime))
    except ValueError as e:
        return runtime, str(e)
    return runtime, None


def test_select_invisible_column_rejected():
    """SELECT SUM(cost) + allowed={public} → ValueError，且不推 result。"""
    sql = "SELECT SUM(cost) AS total_cost FROM dws_store_day"
    runtime, err = _exec(sql, {"public"})

    assert err is not None
    assert "该问题涉及你无权查看的字段" in err
    assert "cost" in err
    # 关键：拒绝发生在执行前，不能有 result 帧
    assert runtime.stream_writer.keys_in_order() == ["stage"]


def test_where_invisible_column_rejected():
    """WHERE cost > 100 → 同样拒绝（投影里没有 cost 也要拦）。"""
    sql = (
        "SELECT store_id, SUM(gmv) AS sales FROM dws_store_day "
        "WHERE cost > 100 GROUP BY store_id"
    )
    runtime, err = _exec(sql, {"public"})

    assert err is not None
    assert "cost" in err
    assert runtime.stream_writer.keys_in_order() == ["stage"]


def test_group_by_and_join_on_invisible_column_rejected():
    """GROUP BY / JOIN ON 里的不可见列也要拦（确认覆盖所有位置）。"""
    by_group = "SELECT store_id, COUNT(*) FROM dws_store_day GROUP BY cost"
    _, err1 = _exec(by_group, {"public"})
    assert err1 is not None and "cost" in err1

    by_join = (
        "SELECT p.sku, SUM(f.amount) FROM fact_order_line f "
        "JOIN dim_product p ON f.product_id = p.product_id AND p.cost_price > 0 "
        "GROUP BY p.sku"
    )
    _, err2 = _exec(by_join, {"public"})
    assert err2 is not None and "cost_price" in err2


def test_visible_column_passes():
    """hq 视角（含 cost）→ SELECT SUM(cost) 正常执行，不抛异常。"""
    sql = "SELECT SUM(cost) AS total_cost FROM dws_store_day"
    runtime, err = _exec(sql, {"public", "cost"}, rows=[{"total_cost": 100}])

    assert err is None
    assert "result" in runtime.stream_writer.keys_in_order()


def test_parse_failure_returns_empty():
    """无法解析的 SQL → referenced_source_columns 返回空列表，不抛异常。"""
    assert referenced_source_columns("SELECT FROM WHERE ((") == []
    assert referenced_source_columns("") == []
    # 解析失败时 1c 不会误拒（交给上游 AST 守卫报错）
    _, err = _exec("SELECT FROM WHERE ((", {"public"})
    assert err is None or "该问题涉及你无权查看的字段" not in err


def test_referenced_source_columns_covers_all_clauses():
    """直接验收集合：SELECT / WHERE / GROUP BY / JOIN ON / HAVING / ORDER BY 全覆盖。"""
    sql = (
        "SELECT s.store_name, SUM(f.amount) AS amt FROM fact_order_line f "
        "JOIN dim_store s ON f.store_id = s.store_id AND s.cost > 0 "
        "WHERE f.discount_amount > 10 "
        "GROUP BY s.store_name HAVING SUM(f.amount) > 0 "
        "ORDER BY amt DESC"
    )
    used = set(referenced_source_columns(sql))
    assert {"store_name", "amount", "store_id", "cost", "discount_amount"} <= used
