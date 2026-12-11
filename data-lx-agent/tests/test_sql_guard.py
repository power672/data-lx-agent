"""SQL 静态守卫单测（fail-closed）。

覆盖 8 条基线用例：3 条通过、5 条拒绝。
"""

import pytest

from app.agent.sql_guard import (
    GuardError,
    assert_no_cartesian,
    assert_no_dangerous_functions,
    assert_readonly,
    assert_single_statement,
    ensure_limit,
    parse_sql,
)


def _check(sql: str) -> None:
    """完整链路：单语句 + 只读。"""
    assert_single_statement(sql)
    assert_readonly(parse_sql(sql))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(order_amount) FROM fact_order",
        "(SELECT 1) UNION (SELECT 2)",
        "WITH t AS (SELECT 1) SELECT * FROM t",
    ],
)
def test_allows_readonly(sql: str) -> None:
    _check(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; DROP TABLE fact_order",
        "WITH t AS (DELETE FROM fact_order) SELECT * FROM t",
        "SELECT * FROM fact_order INTO OUTFILE '/tmp/x'",
        "DROP TABLE fact_order",
        "",
    ],
)
def test_rejects(sql: str) -> None:
    with pytest.raises(GuardError):
        _check(sql)


def _limit_of(sql: str, cap: int = 1000) -> str:
    return ensure_limit(parse_sql(sql), cap).sql(dialect="mysql")


def test_ensure_limit_appends_for_detail() -> None:
    """明细查询无 LIMIT → 追加 1000。"""
    assert "LIMIT 1000" in _limit_of("SELECT * FROM fact_order")


def test_ensure_limit_keeps_pure_aggregate() -> None:
    """纯聚合（无 GROUP BY、投影有聚合函数）→ 不追加。"""
    assert "LIMIT" not in _limit_of("SELECT SUM(order_amount) FROM fact_order")


def test_ensure_limit_appends_for_group_by() -> None:
    """有 GROUP BY → 按明细处理，追加 1000。"""
    out = _limit_of(
        "SELECT store_id, SUM(gmv) FROM dws_store_day GROUP BY store_id"
    )
    assert "LIMIT 1000" in out


def test_cartesian_allows_join_with_on() -> None:
    ast = parse_sql(
        "SELECT * FROM fact_order f JOIN dim_store s ON f.store_id = s.store_id"
    )
    assert_no_cartesian(ast)  # 不抛即通过


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM fact_order JOIN dim_store",
        "SELECT * FROM fact_order, dim_store",
    ],
)
def test_cartesian_rejects(sql: str) -> None:
    with pytest.raises(GuardError):
        assert_no_cartesian(parse_sql(sql))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SLEEP(120)",
        "SELECT BENCHMARK(1000000,MD5('a'))",
        "SELECT LOAD_FILE('/etc/passwd')",
    ],
)
def test_dangerous_function_rejected(sql: str) -> None:
    """禁用函数（拖垮服务 / 读服务器文件）→ 拒绝。"""
    with pytest.raises(GuardError):
        assert_no_dangerous_functions(parse_sql(sql))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(order_amount) FROM fact_order",
        "SELECT COUNT(*) FROM fact_order "
        "WHERE order_date = DATE_SUB(NOW(), INTERVAL 7 DAY)",
    ],
)
def test_normal_function_allowed(sql: str) -> None:
    """聚合与时间函数不得误伤。"""
    assert_no_dangerous_functions(parse_sql(sql))