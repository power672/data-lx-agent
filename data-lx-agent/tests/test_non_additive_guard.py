"""不可加度量守卫（non-additive guard）的判定逻辑单测。

要证明的事：`detect_non_additive` 能识别「不可加度量被跨粒度 SUM」。

这与 `test_fanout_guard.py` 是**两件不同的事**，不要混为一谈：
  - `detect_fanout`      判「行数是否变多」（结构性扇出）
  - `detect_non_additive` 判「不可加的度量是否被累加」（语义性重复）

`target_achievement` 的错误写法里，行数 22 × 1 = 22 没有变多，
所以 `detect_fanout` 放行是**对的**；错在 `SUM(target_gmv)` 被累加 22 次。

六条用例按「该拦的拦、该放的放」排列：

  ① 错写法（JOIN 进来后 SUM 不可加列）        → 必须警告
  ② 正确写法（子查询先聚合）                  → 必须零警告
  ③ 基表自身的 SUM                            → 必须零警告（正向对照）
  ④ area_sqm 已移出声明（C26 教训）           → 必须零警告
  ⑤ 未声明为不可加的列                        → 必须零警告
  ⑥ 可加列在基表上（snapshot 基表 SUM on_hand）→ 必须零警告
  ⑦ 按全唯一键 JOIN（扇出检测放行）           → 仍须警告

③ 是最关键的一条**正向对照**：没有它，「一律禁止 SUM 不可加列」这种
错误实现也能通过 ① 和 ②——它会对 ③ 也报警，但那不是我们要的行为。

④ 是 2026-12-16 由 C26 误杀换来的教训：`dim_store.area_sqm` 曾被声明为
不可加，导致坪效（元/㎡/天）的正确写法被拦。面积在店日粒度下 SUM 得
「㎡·天」，正是该指标的分母——×22 是口径需要，不是重复累加。

⑦ 证明本守卫**不是扇出检测的重复**：全唯一键 JOIN 时行数不变，
`detect_fanout` 正确判为安全，只有本守卫能看到「同一个值被累加 22 次」。
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent.fanout_guard import (  # noqa: E402
    detect_fanout,
    detect_non_additive,
    load_grain,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    """每个用例前后清缓存，避免 grain.yaml 改动被 lru_cache 记住。"""
    load_grain.cache_clear()
    yield
    load_grain.cache_clear()


# ① 错写法：dws_store_day JOIN fact_target，SUM(t.target_gmv)
#    行数没变多（22×1=22），但 target_gmv 被累加 22 次 → 4.33%（应 95.31%）
def test_non_additive_sum_via_join_warns():
    sql = """
        SELECT SUM(d.gmv) / SUM(t.target_gmv) * 100
        FROM dws_store_day d
        JOIN fact_target t
          ON d.store_id = t.store_id AND t.month_key = '2026-11'
        WHERE d.date_id BETWEEN 20261101 AND 20261130
    """
    warnings = detect_non_additive(sql)
    assert len(warnings) == 1, warnings
    assert "target_gmv" in warnings[0]
    assert "fact_target" in warnings[0]
    # 文案要指向问题所在，但**不给具体 SQL 改写**：
    # C26 证明「改为子查询先聚合」这条建议会把坪效从 107.69 改成 2369.24。
    assert "跨粒度" in warnings[0]
    # 反向断言：不得再出现写死的改写片段（否则模型照抄会把对的改错）
    assert "SELECT SUM(" not in warnings[0], (
        "警告文案不应包含具体 SQL 改写建议——AST 看不到指标口径，"
        "守卫只描述问题，改写交给 correct_sql 结合口径处理"
    )


# ② 正确写法：子查询先聚合，SUM 的基表就是 fact_target → 零警告
def test_non_additive_sum_via_subquery_ok():
    sql = """
        SELECT SUM(d.gmv)
             / (SELECT SUM(target_gmv) FROM fact_target WHERE month_key = '2026-11')
             * 100
        FROM dws_store_day d
        WHERE d.date_id BETWEEN 20261101 AND 20261130
    """
    assert detect_non_additive(sql) == []


# ③ 正向对照：不可加列作为**基表**被 SUM，是合法的（就是这个粒度上的一份）
def test_non_additive_sum_on_base_table_ok():
    assert detect_non_additive("SELECT SUM(target_gmv) FROM fact_target") == []


# ④ area_sqm 已移出 non_additive（C26 教训）：即使 JOIN 后 SUM 也零警告
def test_area_sqm_not_declared_any_more():
    """`dim_store.area_sqm` 不再声明为不可加，因此 JOIN 后 SUM 放行。

    这曾是「必须警告」的用例，2026-12-16 由 C26（坪效）误杀改为
    「必须零警告」：
      SUM(dws_store_day.gmv)/SUM(dim_store.area_sqm)   → 107.6926（正确）
      SUM(gmv)/(子查询 SUM(area_sqm))                  → 2369.2381（元/㎡/月，错）
    面积在店日粒度上求和 = 门店面积 × 22 = ㎡·天，正是「元/㎡/天」的分母。
    ×22 是口径需要，不是重复累加——所以这一列不具备「任何口径都错」的性质。
    """
    sql = """
        SELECT SUM(d.gmv) / SUM(s.area_sqm)
        FROM dws_store_day d
        JOIN dim_store s ON d.store_id = s.store_id
    """
    assert detect_non_additive(sql) == []


# ⑤ 未声明为不可加的列（gmv 在两张表里都不在 non_additive）→ 零警告
def test_undeclared_column_no_warning():
    sql = """
        SELECT SUM(t.target_gmv) / SUM(d.gmv)
        FROM dws_store_day d
        JOIN fact_target t ON d.store_id = t.store_id
    """
    warnings = detect_non_additive(sql)
    # 只有 target_gmv 该报；gmv 不该报
    assert len(warnings) == 1, warnings
    assert "target_gmv" in warnings[0]
    # 逐条核对「表.列」前缀，避免 target_gmv 混淆 gmv 的子串匹配
    assert not any(
        w.startswith("dws_store_day.gmv ") for w in warnings
    ), "dws_store_day.gmv 未声明为不可加，不该报"


# ⑥ snapshot_inventory 作为基表 SUM(on_hand)：主表求和，零警告
def test_snapshot_inventory_base_table_ok():
    assert detect_non_additive("SELECT SUM(on_hand) FROM snapshot_inventory") == []


# ⑦ 新守卫的独有价值：扇出检测放行，本守卫仍命中
def test_full_unique_key_join_still_warns():
    """按全唯一键 JOIN 时 fanout_guard 放行，但 non_additive 仍应命中。

    这是新守卫独有的价值——证明它不是扇出检测的重复。

    fact_target 的唯一键是 (store_id, month_key)。ON 条件同时给出
    store_id 与 month_key（后者以常量等值形式出现，仍使每个左行只匹配
    1 条右行），行数 22 × 1 = 22 不变，`detect_fanout` 判「安全」——
    这是**对的**：它只看行数。

    但 SUM(t.target_gmv) 仍被累加 22 次（每个店的月目标被该店的 22 个
    店日行各取一次），达成率 4.33% vs 正确 95.31%。行数没变多，
    值却放大了——这一类只有本守卫能看见。
    """
    sql = """
        SELECT SUM(d.gmv) / SUM(t.target_gmv)
        FROM dws_store_day d
        JOIN fact_target t
          ON d.store_id = t.store_id AND t.month_key = '2026-11'
    """
    fanout = detect_fanout(sql)
    non_add = detect_non_additive(sql)

    # 扇出检测判安全（无「扇出」字样），这是本用例的前提
    assert not any("扇出" in w for w in fanout), fanout
    # 但不可加守卫必须命中
    assert len(non_add) == 1, non_add
    assert "target_gmv" in non_add[0]


# 兜底：解析失败返回警告而非抛异常（调用方不必包 try）
def test_unparseable_sql_returns_warning():
    warnings = detect_non_additive("SELECT SUM( FROM WHERE")
    assert len(warnings) == 1
    assert "无法解析" in warnings[0]
