"""fanout_guard 的判定逻辑单测。

要证明的事：`detect_fanout` 能识别「按非唯一键 JOIN 右表」造成的扇出。

六条用例按"该放的放、该拦的拦"排列，其中 ①② 是**正向对照**：
只有拦得出警告、又放得过合法 JOIN，才能说明判定依据是"唯一性"
而不是"看见 JOIN 就报警"或"什么都不报"。

③–⑥ 覆盖四类真实风险：
③ 非唯一业务列（category_l1 不是 dim_product 的唯一键）
④ dim_date 的 month_key——本变更的起因（C13 放大 18.53 倍）
⑤ 未声明的表——未知不等于安全
⑥ 复合键只给一部分——部分匹配仍不唯一

另加两条兜底：解析失败要返回警告而非抛异常（否则调用方得包 try），
以及 USING 写法。USING 是 MySQL 常见的等值连接写法，
只看 ON 会漏掉它——这条是防止"只测了 ON 路径"。
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent.fanout_guard import detect_fanout, load_grain  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_grain():
    """每条用例前清缓存，避免测试之间通过模块级缓存互相影响。"""
    load_grain.cache_clear()
    yield
    load_grain.cache_clear()


def test_no_join_returns_empty() -> None:
    """① 不 JOIN → 空。单表聚合不存在扇出。"""
    sql = "SELECT SUM(gmv) FROM dw.ads_store_month WHERE month_key = '2026-11'"
    assert detect_fanout(sql) == []


def test_join_on_unique_key_is_clean() -> None:
    """② 按唯一键 JOIN → 空（正向对照）。

    dim_store 的唯一键就是 store_id，按它 JOIN 一个门店只匹配一行，
    不产生放大。若这条报警，说明判据过严（误杀合法 JOIN）。
    """
    sql = (
        "SELECT SUM(a.gmv) FROM dw.ads_store_month a "
        "JOIN dw.dim_store s ON a.store_id = s.store_id "
        "WHERE a.month_key = '2026-11'"
    )
    assert detect_fanout(sql) == []


def test_join_on_non_unique_column_warns() -> None:
    """③ 按非唯一键 JOIN（category_l1）→ 有警告。

    dim_product 的唯一键是 product_id；category_l1 只是品类属性，
    一个品类有多行 SKU，按它 JOIN 会把订单行乘以该品类的 SKU 数。
    """
    sql = (
        "SELECT SUM(f.order_amount) FROM dw.fact_order f "
        "JOIN dw.dim_product p ON p.category_l1 = f.channel_id"
    )
    warnings = detect_fanout(sql)
    assert warnings, "按 category_l1 JOIN dim_product 应报扇出"
    assert any("dim_product" in w for w in warnings), f"警告未点名 dim_product：{warnings}"


def test_join_dim_date_on_month_key_warns() -> None:
    """④ `JOIN dim_date ON month_key` → 有警告且点名 dim_date。

    这是本变更的起因：dim_date 是日粒度，month_key 只是属性，
    按月键 JOIN 使每条月行乘以该月天数，C13 因此放大 18.53 倍。
    """
    sql = (
        "SELECT SUM(a.gmv) FROM dw.ads_store_month a "
        "JOIN dw.dim_date d ON a.month_key = d.month_key "
        "WHERE d.year_key = 2026"
    )
    warnings = detect_fanout(sql)
    assert warnings, "JOIN dim_date ON month_key 应报扇出"
    joined = " ".join(warnings)
    assert "dim_date" in joined, f"警告未点名 dim_date：{warnings}"
    assert "month_key" in joined, f"警告未点名连接键 month_key：{warnings}"


def test_undeclared_table_warns() -> None:
    """⑤ 未在 grain.yaml 声明的表 → 有警告。

    「未声明的表不能假定唯一」：没有声明就无法判断是否会放大，
    此时放行等于赌它唯一。fail-closed 的方向是报警。
    """
    sql = (
        "SELECT * FROM dw.ads_store_month a "
        "JOIN dw.zzz_unknown z ON a.store_id = z.store_id"
    )
    warnings = detect_fanout(sql)
    assert warnings, "未声明的右表应报扇出"
    assert any("zzz_unknown" in w for w in warnings), f"警告未点名该表：{warnings}"


def test_composite_unique_partial_match_warns() -> None:
    """⑥ 复合键只给一部分 → 有警告。

    ads_store_month 的唯一键是 (store_id, month_key)。
    只 ON store_id 时，一个门店匹配到它的多个月份行 → 扇出。
    反过来（给全两个键）必须放行，见 test_composite_unique_full_match_is_clean。
    """
    sql = (
        "SELECT SUM(f.order_amount) FROM dw.fact_order f "
        "JOIN dw.ads_store_month a ON f.store_id = a.store_id"
    )
    warnings = detect_fanout(sql)
    assert warnings, "复合键只给 store_id 应报扇出"
    joined = " ".join(warnings)
    assert "store_id" in joined, f"警告未点名连接键：{warnings}"
    assert "month_key" in joined, f"警告未点名缺失的 month_key：{warnings}"


# --- 以下两条是补充：一条正向对照、一条防"只看 ON" ---


def test_composite_unique_full_match_is_clean() -> None:
    """复合键给全 → 空（⑥ 的正向对照）。

    没有这条，⑥ 的"缺成员就报警"可以靠"复合键表一律报警"通过——
    那是误杀，会把所有对 ads_store_* 的合法 JOIN 都拦下。
    """
    sql = (
        "SELECT SUM(f.order_amount) FROM dw.fact_order f "
        "JOIN dw.ads_store_month a "
        "  ON f.store_id = a.store_id AND f.date_id = a.month_key"
    )
    assert detect_fanout(sql) == []


def test_using_syntax_detected() -> None:
    """USING 写法也要判：只看 ON 会漏掉 MySQL 常见的等值连接。"""
    sql = (
        "SELECT SUM(a.gmv) FROM dw.ads_store_month a "
        "JOIN dw.dim_date d USING (month_key)"
    )
    warnings = detect_fanout(sql)
    assert warnings, "USING (month_key) 连 dim_date 应报扇出"
    assert any("dim_date" in w for w in warnings), f"警告未点名 dim_date：{warnings}"


def test_unparseable_sql_returns_warning() -> None:
    """解析失败 → 返回一条警告，不抛异常。

    调用方（validate_sql）在解析失败时的语义是"拒"而非"崩"；
    若这里抛异常，接入点就得额外包 try，容易漏。
    """
    warnings = detect_fanout("SELECT FROM WHERE JOIN ON ((((")
    assert warnings, "无法解析的 SQL 应返回警告而非空列表"
    assert any("无法解析" in w for w in warnings), f"警告未说明原因：{warnings}"
