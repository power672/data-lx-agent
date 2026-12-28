"""结果层不变量（result-invariants）的判据与边界。

要证明四件事：

1. **两条不变量在真实失败形态上真的命中**。核心验收不是「函数能跑」，
   而是「把 C02 那次真实输出喂进去必须命中」——所以
   `test_i1_real_c02_sample_hits` 用的是**真实 SQL 原文 + 真实行**，
   不是为通过而构造的最小样例。构造样例只证明逻辑自洽，证明不了「拦得住」。

2. **每条都有明确的误报边界，且边界行为是「不命中」而不是「误命中」**。
   两条不变量的共同风险是「合法答案被标成疑似」，而它们**不阻断**，
   所以误报的代价是文案噪声而非错误结论——但这不等于可以放任：
   每条都配了「合法场景不命中」的用例。

3. **I2（全 NULL）已被删除，其判据不再存在**。曾试过
   「行数 > 0 且所有列值都是 None」，实测 42 条 × 3 轮命中 6 次**全部误报**：
   裸聚合在空输入集上必然返回 1 行 NULL，那是**标准语义**，且 C06/C35
   的 gold 正是期望 NULL/空。**它标记的是正确答案。**
   本文件保留一条 `test_all_null_is_no_longer_an_invariant` 守住「它不会再回来」，
   原因见 `app/agent/result_invariants.py` 模块 docstring 末节。

4. **入口绝不抛异常**（反证 ⑧）。现有检查全部打洞成 raise 之后，
   `check_result_invariants` 仍须返回 `[]`。这条反证的现实意义：
   若结果层检查自己会抛，它就成了新的失败源——比不检查更糟，
   因为它把「答案可疑」升级成「查询失败」。

为什么反证 ⑧ 是「重放断言」而不是「改源码再跑」：
与 `test_session_write.py` 的 `test_counter_proof_*` 同一取向——让测试自己
打洞再断言，红绿当场可见，不依赖谁记得手动改回来。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent import result_invariants as ri  # noqa: E402

check_self_denominator = ri.check_self_denominator
check_zero_fallback = ri.check_zero_fallback
check_result_invariants = ri.check_result_invariants


# ── 真实样本（核心验收）───────────────────────────────────────────────────
#
# 来源：2026-12-28 10:10 那次 C02 失败的**真实输出**，逐字复制，未做任何改写。
# 失败机制：内层 `GROUP BY` 出全部分组，外层 `WHERE` 只留「膨化」，
# `SUM(...) OVER ()` 在 WHERE 之后求值 → 分母只剩这一行 → 占比恒 100.00。
C02_REAL_SQL = """SELECT
  t.category_l1,
  t.sales_amount,
  ROUND(t.sales_amount * 100 / SUM(t.sales_amount) OVER (), 2) AS category_share_pct
FROM (
  SELECT
    f.category_l1,
    SUM(f.amount) AS sales_amount
  FROM fact_order_line f
  JOIN dim_date d ON f.date_id = d.date_id
  WHERE d.month_key = '2026-11'
  GROUP BY f.category_l1
) t
WHERE t.category_l1 = '膨化'
"""

C02_REAL_ROWS = [{'category_l1': '膨化', 'category_share': '100.000000'}]


# ── I1：自吞分母 ──────────────────────────────────────────────────────────


def test_i1_real_c02_sample_hits():
    """核心验收：真实 C02 输出必须命中 suspect_self_denominator。

    这条比其余所有用例都重要。条件写宽了会误报，写窄了这条就红——
    它是「本变更到底有没有解决问题」的唯一判据。
    """
    findings = check_self_denominator(C02_REAL_SQL, C02_REAL_ROWS)
    assert len(findings) == 1, (
        f"真实 C02 样本必须命中 1 条，实际 {len(findings)} 条："
        f"{[f.code for f in findings]}。"
        "若为 0，说明 I1 的四条件有一处写得太窄（窗口函数识别 / GROUP BY 识别 /"
        "单行判定 / 100% 容差），本变更等于没做。"
    )
    f = findings[0]
    assert f.code == 'suspect_self_denominator'
    # 文案纪律：写「疑似」不写「错误」——命中的可能是合法答案
    assert '疑似' in f.message, "文案必须写「疑似」，不能断言这是错误"
    assert 'category_share' in f.message, "必须点名是哪一列可疑，否则用户无从判断"
    assert f.evidence['columns'] == ['category_share']
    assert f.evidence['row_count'] == 1


def test_i1_legal_single_group_100pct_still_hits_but_is_marked_suspect():
    """已知误报场景也必须命中——但文案是「疑似」，且**不阻断**。

    单维度只有 1 个分组时占比 100% 是合法答案，可 I1 的结构签名与此完全相同，
    分不开。本用例把这个事实钉住：**命中 ≠ 判错**。
    若哪天有人加了阻断逻辑，这条会让他先想清楚代价。
    """
    sql = """SELECT c.name,
                    ROUND(SUM(f.amount) * 100 / SUM(SUM(f.amount)) OVER (), 2) AS share
             FROM fact_order_line f JOIN dim_category c ON f.cat_id = c.id
             GROUP BY c.name HAVING c.name = '膨化'"""
    rows = [{'name': '膨化', 'share': '100.000000'}]
    findings = check_self_denominator(sql, rows)
    assert len(findings) == 1, "结构与 C02 相同，应同样命中（不阻断，只是标记）"


def test_i1_no_hit_when_multiple_groups():
    """多行结果不命中：分组没被外层 WHERE 截成单行，分母正常。"""
    sql = """SELECT c.name,
                    ROUND(SUM(f.amount) * 100 / SUM(SUM(f.amount)) OVER (), 2) AS share
             FROM fact_order_line f JOIN dim_category c ON f.cat_id = c.id
             GROUP BY c.name"""
    rows = [{'name': '膨化', 'share': '41.20'}, {'name': '饮料', 'share': '58.80'}]
    assert check_self_denominator(sql, rows) == [], (
        "多行时占比不必为 100%，分母未被吞，不该命中"
    )


def test_i1_no_hit_without_window_or_group_by():
    """缺窗口函数或缺 GROUP BY 都不命中——这是 I1 的两个必要条件。"""
    # 有 GROUP BY、有 100%、单行，但没有窗口函数：占比是硬编码或简单除法
    sql_group_only = ("SELECT category_l1, 100.0 AS share FROM fact_order_line "
                      "GROUP BY category_l1 LIMIT 1")
    rows = [{'category_l1': '膨化', 'share': '100.0'}]
    assert check_self_denominator(sql_group_only, rows) == [], (
        "没有 OVER( 就没有「分母被窗口函数吞掉」的可能"
    )

    # 有窗口函数、有 100%、单行，但没有 GROUP BY：分母本来就只有一行
    sql_window_only = "SELECT SUM(amount) * 100 / SUM(SUM(amount)) OVER () AS share FROM fact_order_line"
    assert check_self_denominator(sql_window_only, rows) == [], (
        "没有分组时单行占比 100% 是正常的，不属于本签名"
    )


def test_i1_ranking_window_not_treated_as_denominator():
    """纯排名窗口函数（ROW_NUMBER 等）不算「带分母语义」，不命中。

    这条防的是 `_has_window` 把「有 OVER(」当成「有分母」——
    `ROW_NUMBER() OVER (ORDER BY x)` 里没有分母，它的 100 不可能是占比。
    """
    sql = """SELECT category_l1,
                    ROW_NUMBER() OVER (ORDER BY SUM(amount) DESC) AS rn,
                    100 AS share_pct
             FROM fact_order_line GROUP BY category_l1 LIMIT 1"""
    rows = [{'category_l1': '膨化', 'rn': 1, 'share_pct': 100}]
    assert check_self_denominator(sql, rows) == [], (
        "ROW_NUMBER 的 OVER 不含分母，不该被当成自吞分母"
    )


# ── I2：全 NULL（已删除）─────────────────────────────────────────────────


def test_all_null_is_no_longer_an_invariant():
    """守住「全 NULL 不作为异常信号」：函数与 code 都不许回来。

    曾实现过 `check_all_null` → `suspect_all_null`，实测 42 条 × 3 轮命中
    6 次**全部误报**。根因是方向反了，不是「不可用」：

    　`SELECT SUM(x) FROM t WHERE <匹配 0 行>` **必然返回 1 行 NULL**，
    　这是 SQL 标准语义；而 C06/C35/C38 这类用例的 gold **正是期望 NULL/空**。
    　**它标记的是正确答案。**

    在 `GROUP BY` 场景下又基本不会命中（分组无数据 = 0 行，不是 1 行 NULL），
    两种场景都无用，故删除。

    这条用例的作用：若有人凭「全 NULL 看起来像错」的直觉把它加回来，
    这里会立刻红，并强制他读到上面这段为什么不能靠结构签名判全 NULL。
    真要抓「选错列导致全 NULL」，需要**先有指标类型信息**（知道这列本该非空），
    那是语义层（E4）之后的事。
    """
    assert not hasattr(ri, 'check_all_null'), (
        "check_all_null 已删除：它标记的是裸聚合在空集上的正确答案。"
        "若要重新引入，请先解决「怎么知道这一列本该非空」——那需要指标类型信息，"
        "不是结构签名能猜的。见模块 docstring 末节。"
    )
    # code 层面也守住：即便有人换个函数名重写，同一 code 不该再现
    sql = "SELECT SUM(gmv) AS gmv FROM ads_store_month WHERE month_key = '2024-11'"
    codes = {f.code for f in check_result_invariants(sql, [{'gmv': None}])}
    assert 'suspect_all_null' not in codes, (
        "全 NULL 不再产生 result_warning：1 行 NULL 是裸聚合的标准语义"
    )


# ── I3：零兜底 ────────────────────────────────────────────────────────────


def test_i3_zero_with_coalesce_sum_hits():
    """结果有 0 且 SQL 用 COALESCE(SUM(...)) → 命中（C06 的现实形态）。"""
    sql = ("SELECT COALESCE(SUM(gmv), 0) AS gmv FROM fact_order "
           "WHERE store_id = 999")
    rows = [{'gmv': 0}]
    findings = check_zero_fallback(sql, rows)
    assert len(findings) == 1
    assert findings[0].code == 'suspect_zero_fallback'
    assert findings[0].evidence['columns'] == ['gmv']


def test_i3_zero_without_fallback_does_not_hit():
    """有 0 但没用 COALESCE/IFNULL(SUM( → 不命中：真·零销售是合法答案。"""
    sql = "SELECT SUM(gmv) AS gmv FROM fact_order WHERE store_id = 999"
    rows = [{'gmv': 0}]
    assert check_zero_fallback(sql, rows) == [], (
        "没用兜底函数时，0 就是 0，不该被标"
    )


def test_i3_fallback_without_zero_does_not_hit():
    """用了兜底但结果不为 0 → 不命中：兜底没被触发，没有撒谎。"""
    sql = "SELECT COALESCE(SUM(gmv), 0) AS gmv FROM fact_order"
    rows = [{'gmv': 12345}]
    assert check_zero_fallback(sql, rows) == []


# ── 入口：汇总 + 绝不抛异常（反证 ⑧）────────────────────────────────────


def test_entry_runs_all_invariants_and_returns_all_findings():
    """两条同时命中时，入口必须把两条全返回——不做「命中一条就返回」的短路。"""
    sql = ("SELECT COALESCE(SUM(amount), 0) AS amount, "
           "ROUND(SUM(amount) * 100 / SUM(SUM(amount)) OVER (), 2) AS share "
           "FROM fact_order_line GROUP BY category_l1")
    rows = [{'amount': 0, 'share': '100.00'}]
    codes = {f.code for f in check_result_invariants(sql, rows)}
    assert codes == {'suspect_self_denominator', 'suspect_zero_fallback'}, (
        f"应同时命中 I1 与 I3，实际 {codes}"
    )


def test_counter_proof_entry_never_raises(monkeypatch):
    """反证 ⑧：把现有检查全部改成抛异常，入口仍须返回 [] 且不抛。

    现实意义：结果层检查若自己会抛，它就从「多知道一点」变成**新的失败源**——
    把「答案可疑」升级成「查询失败」，比不检查更糟。这条反证守的就是
    `check_result_invariants` 里的 try/except，删掉它这条立刻红。

    做法：monkeypatch 掉两个纯函数（它们是模块级名字，入口按名字查表调用），
    然后**重放入口的前置断言**——正常状态下 C02 样本命中，打洞后返回 []。
    两者都成立，才说明 try/except 真的在兜。

    注：`check_all_null` 已删除，故这里只打两个洞（原为三个）。
    """
    # 前提：正常状态下同样输入是命中的（否则「返回空」证明不了兜底生效）
    assert check_result_invariants(C02_REAL_SQL, C02_REAL_ROWS), (
        "前提不成立：正常状态下 C02 样本就不命中，本反证测不到 try/except"
    )

    def _boom(*_a, **_kw):
        raise RuntimeError('打洞：故意抛异常')

    monkeypatch.setattr(ri, 'check_self_denominator', _boom)
    monkeypatch.setattr(ri, 'check_zero_fallback', _boom)

    got = check_result_invariants(C02_REAL_SQL, C02_REAL_ROWS)
    assert got == [], (
        "反证失败：现有检查都抛异常时入口没有兜住——"
        "说明 check_result_invariants 里的 try/except 被删了，"
        "结果层检查已经变成新的失败源"
    )


def test_entry_returns_empty_on_ordinary_result():
    """普通正常结果不命中任何一条——避免「全体标黄」导致标记失去信息量。"""
    sql = ("SELECT category_l1, SUM(amount) AS amount FROM fact_order_line "
           "GROUP BY category_l1")
    rows = [{'category_l1': '膨化', 'amount': '1234.5'},
            {'category_l1': '饮料', 'amount': '987.6'}]
    assert check_result_invariants(sql, rows) == []
