"""贡献度意图识别与固定模板的单测（M4 第 3 步）

被测：app/agent/nodes/plan_analysis.py
  - 三条命中条件（贡献词 / compare_with / 已声明维度）缺一即不命中
  - 模板 SQL 的三个坑（分母同源子查询 / IFNULL / JOIN dim_store）
  - 排序方向（上行 DESC / 下行 ASC / 无方向词默认 ASC）——方向不影响是否命中

为什么这些断言值得存在：
这条路径**绕过了 LLM**。模型写错 SQL 会被 validate_sql 的 EXPLAIN 拦住并触发
correct_sql 重试；而模板写错是**确定性地错**——同一份错模板会对每一个问题
给出同样错的答案，且没有任何一层会怀疑它。所以模板的每一处口径都要有单测钉住。

不启服务、不连库、不调模型：被测函数是纯函数。
"""

import asyncio

from app.agent.nodes.plan_analysis import (
    build_contribution_sql,
    plan_analysis,
)


# ==================== 桩 ====================


class _StubWriter:
    def __init__(self):
        self.chunks = []

    def __call__(self, chunk):
        self.chunks.append(chunk)


class _StubRuntime:
    """只提供 stream_writer，plan_analysis 不用其他 context 字段。"""

    def __init__(self):
        self.stream_writer = _StubWriter()


def _state(query, month_key=None, compare_with=None):
    time_range = None
    if month_key or compare_with:
        time_range = {
            "granularity": "month",
            "week_key": None,
            "month_key": month_key,
            "year_key": None,
            "start": 20261201,
            "end": 20261231,
            "compare_with": compare_with,
        }
    return {"query": query, "time_range": time_range}


def _run(state):
    rt = _StubRuntime()
    out = asyncio.run(plan_analysis(state, rt))
    return out, rt


# ==================== ① 命中 ====================


def test_contribution_intent_hits_and_builds_sql():
    """「12 月比 11 月少了多少，哪些门店拉下来的」→ 命中，sql 非空。

    「少了多少」提供了对比意图，「哪些门店」提供对象，「拉下来」提供方向，
    `compare_with` 由 resolve_time 写入——三条命中条件齐备。
    """
    out, rt = _run(_state(
        "2026 年 12 月销售额比 11 月降了多少，是哪些门店拉下来的",
        month_key="2026-12", compare_with="2026-11",
    ))

    assert out.get("analysis_intent") == "contribution"
    assert out.get("sql"), "命中却没生成 SQL"
    assert "ads_store_month" in out["sql"]
    assert "s.store_name" in out["sql"]

    # 主窗口写「当期」、对比窗口写「对比期」——顺序不能反，
    # 反了差值符号就反，用户看到的「跌」会变成「涨」。
    sql = out["sql"]
    i_cmp = sql.index("AS 对比期")
    i_base = sql.index("AS 当期")
    assert i_cmp < i_base
    assert "'2026-11'" in sql[:i_cmp] + sql[i_cmp:i_base]  # 对比期用 11 月

    # 命中时推送 sql 帧，前端「查看 SQL」才能看到模板产出
    assert any("sql" in c for c in rt.stream_writer.chunks)


# ==================== ② 未命中：无 compare_with ====================


def test_no_compare_window_does_not_hit():
    """有贡献词、有维度，但只有**一个**窗口 → 不命中（return {}）。

    单个窗口谈不上「贡献」：没有对比就没有差值，也没有分母。
    这一条同时守住「11 月比 10 月」的情形——那个由第 1 步的边界闸门先拦成
    clarify，轮不到本节点；此处测的是**没有 compare_with 时本节点绝不乱写 sql**。
    """
    out, rt = _run(_state(
        "2026 年 11 月哪些门店销售额拉下来最多",
        month_key="2026-11", compare_with=None,
    ))

    assert out == {}, f"无对比窗口却写了 state：{out}"
    assert not any("sql" in c for c in rt.stream_writer.chunks)


# ==================== ③ 未命中：普通聚合问句 ====================


def test_plain_aggregation_does_not_hit():
    """无贡献词的普通聚合问句 → return {}，一个字都不写。

    这是最重要的一条：它守住既有 37 条用例。本节点插在 resolve_time 之后，
    每一个请求都会经过它——只要它误命中一次，就有一条原本正常的问句被换成
    模板 SQL（答非所问），而且不会报错。
    """
    cases = [
        "2026 年 11 月全国销售额是多少",
        "长沙各门店 2026 年 11 月销售额排名前三",
        "膨化品类 2026 年 11 月销售额占比多少",
        "2026 年 12 月的销售额比 11 月涨了多少百分比",  # 有对比、无贡献词
    ]
    for q in cases:
        out, _ = _run(_state(q, month_key="2026-12", compare_with="2026-11"))
        assert out == {}, f"普通问句被误命中：{q} -> {out}"


# ==================== ④⑤⑥ 模板三个坑 ====================


def test_sql_has_ifnull_on_both_windows():
    """坑②：两窗聚合必须 IFNULL(...,0)。

    某店某月零行时 `SUM(CASE WHEN ...)` 返回 NULL。前端
    `analyzeResult()` 用**第一行**的值判断列是不是数值列，
    `isNumeric(null)` 为假 → 「当期」被当维度列 → 落成 chart 而不是 table。
    """
    sql = build_contribution_sql("门店", "2026-12", "2026-11")
    assert sql.count("IFNULL(") >= 2, "两窗聚合都要 IFNULL"
    assert "IFNULL(SUM(CASE WHEN a.month_key = '2026-12'" in sql
    assert "IFNULL(SUM(CASE WHEN a.month_key = '2026-11'" in sql
    # 差值本身也是两个 IFNULL 相减，不能再套一层裸 SUM
    assert "0)) - (IFNULL" in sql


def test_sql_percentage_parenthesized():
    """占比的**整个差**必须被括起来，否则除法先算（实跑抓到的真缺陷）。

    修前生成：`ROUND((X) - (Y) / NULLIF(...) * 100, 2)`
    —— 因为 v_base / v_cmp 自带外层括号，实际是 `(X) - (Y)/NULLIF*100`，
    除法优先，占比变成「当期 − 每元占比」。2026-12-19 实跑得 2,047,489%，
    正确值应是 2.46%。

    这类错误最危险的地方：SQL 完全合法、EXPLAIN 通过、validate_sql 的静态守卫
    和扇出检测都不报，只有把结果拿人眼看才发现。模板绕过了 LLM，也就绕过了
    「模型出错 → EXPLAIN 报错 → correct_sql 重试」这条自动纠错路径。
    """
    sql = build_contribution_sql("门店", "2026-12", "2026-11")

    # 占比行必须是 `ROUND(( <差> ) / NULLIF( <总差> , 0) * 100, 2)`
    import re

    m = re.search(r"ROUND\((\(.*?\)) / NULLIF\(", sql, re.S)
    assert m, f"占比表达式形态不符合预期：{sql}"
    numerator = m.group(1)
    # 分子必须是一个整体括号，且内部是「两窗相减」，不是单个窗口
    assert numerator.startswith("((") or numerator.startswith("(IFNULL"), numerator
    assert "END), 0)) - (IFNULL" in numerator or ") - (IFNULL" in numerator
    # 分子末尾必须闭合到与开头配对的括号，保证减法在除法之前完成
    depth = 0
    for ch in numerator:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            assert depth >= 0
    assert depth == 0, f"分子括号不配对：{numerator}"
    # 分子里两窗都出现（说明是整个差，不是单窗）
    assert "'2026-12'" in numerator and "'2026-11'" in numerator


def test_sql_denominator_is_subquery_not_window_function():
    """坑①：分母必须是同源标量子查询，不能用 SUM(...) OVER ()。

    窗函数不能与同层 GROUP BY 共存；而且 OVER() 的分母会跟着 GROUP BY
    变化，算出来的占比不再是「占全体总差」，各行相加不再有意义。
    """
    sql = build_contribution_sql("门店", "2026-12", "2026-11")

    assert "OVER (" not in sql.upper().replace("OVER(", "OVER ("), "不得使用窗函数"
    assert "OVER(" not in sql.upper(), "不得使用窗函数"

    # 分母由两条独立子查询相减构成，且表名与口径与主查询一致
    assert "NULLIF(" in sql
    assert sql.count("SELECT SUM(x.gmv) FROM ads_store_month x WHERE x.month_key") == 2
    assert "'2026-12'" in sql and "'2026-11'" in sql


def test_sql_joins_dim_store_for_label():
    """坑③：必须 JOIN dim_store——汇总表只有 store_id，展示要 store_name。"""
    sql = build_contribution_sql("门店", "2026-12", "2026-11")
    assert "JOIN dim_store s ON a.store_id = s.store_id" in sql
    assert "s.store_name AS 维度" in sql
    # 分组用 store_id（稳定）、展示用 store_name（可读）
    assert "GROUP BY s.store_id, s.store_name" in sql
    # Top N 按差值升序：先列跌得最多的，正是「谁拉下来的」的答案
    assert "ORDER BY 差值 ASC" in sql
    assert "LIMIT 10" in sql


# ==================== ⑧⑨⑩ 排序方向 ====================
#
# 这三条守的是同一件事的三种情形：**方向只看问句用词，且不改变是否命中**。
# ⑧ 上行 → DESC；⑨ 下行 → ASC；⑩ 无方向词 → 默认 ASC（有意为之）。
#
# 为什么值得单独钉：改动前一律 ASC，问「涨得最多」时第一行是**跌得最多**的店，
# 数据全对、顺序全反。这类错不会报错，只会让用户看到相反的结论。


def test_up_words_order_desc():
    """⑧「哪些门店涨得最多」→ ORDER BY 差值 DESC（先列涨得最多的）。"""
    out, _ = _run(_state(
        "2026 年 12 月销售额比 11 月涨了多少，哪些门店涨得最多",
        month_key="2026-12", compare_with="2026-11",
    ))

    assert out.get("analysis_intent") == "contribution"
    sql = out["sql"]
    assert "ORDER BY 差值 DESC" in sql, f"上行词没走 DESC：\n{sql}"
    assert "ORDER BY 差值 ASC" not in sql


def test_down_words_order_asc():
    """⑨「哪些门店拉下来的」→ ORDER BY 差值 ASC（先列跌得最多的）。"""
    out, _ = _run(_state(
        "2026 年 12 月销售额比 11 月降了多少，是哪些门店拉下来的",
        month_key="2026-12", compare_with="2026-11",
    ))

    assert out.get("analysis_intent") == "contribution"
    sql = out["sql"]
    assert "ORDER BY 差值 ASC" in sql, f"下行词没走 ASC：\n{sql}"
    assert "ORDER BY 差值 DESC" not in sql


def test_neutral_words_default_asc():
    """⑩「哪些门店贡献最大」→ 默认 ASC。**这是有意为之，不是没实现。**

    「贡献最大」的方向取决于总量往哪走：
      - 总量下降时，贡献最大 = 拉下来最多（负差值里最负的）= ASC 第一行
      - 总量上升时，贡献最大 = 涨得最多（正差值里最大的）= DESC 第一行
    本节点看不到总量（那要先跑一次聚合，为排序方向多查一次库不值当），
    故默认 ASC，并把差值符号留在结果里让用户自己判。

    若把这条改成 DESC 或改成「猜总量」，它就变成一条**会给出反面结论**的
    静默错误——比现在这样（顺序可能不理想，但差值符号诚实）更糟。
    """
    out, _ = _run(_state(
        "2026 年 12 月销售额比 11 月少了多少，哪些门店贡献最大",
        month_key="2026-12", compare_with="2026-11",
    ))

    assert out.get("analysis_intent") == "contribution"
    sql = out["sql"]
    assert "ORDER BY 差值 ASC" in sql, f"无方向词应默认 ASC：\n{sql}"
    # 差值列必须留在投影里 —— 默认方向靠它让用户自己判涨跌
    assert "AS 差值" in sql
