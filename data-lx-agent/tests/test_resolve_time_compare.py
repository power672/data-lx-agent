"""双窗口时间解析单测（`analytics-period-compare` 第 1 步）

背景（为什么需要这个文件）：
`time_range.compare_with` 自 `state.py` 定义起就是个死字段——
只有类型声明，`_range()` 只赋 `None`，全仓从未被写入非 None、从未被读取。
「11 月销售额比 10 月涨了多少」这类问句因此只解析出单窗口，
模型自己猜对比对象：猜对了（C19）是运气，猜错了就是"涨了 3202 万"。

本文件守三件事：
1. 「A 比 B」能同时解析出主窗口与对比窗口（断言 1、2）
2. 没有比较意图时不得多写 compare_with（断言 3）——否则会把 36 条基线改坏
3. `_range()` 的返回值必须含全部键（断言 4）——`add_extra_context._time_section`
   用下标访问，漏键即 KeyError，属静默失败点

不启服务、不连库：只测纯函数。
"""

from datetime import date

from app.agent.nodes.resolve_time import _range, expand_key, parse_time

# as_of 取 2026-12-08：与实测数据上界同日，且当天为周二（ISO 2026-W50）
AS_OF = date(2026, 12, 8)


# ── 断言 1：绝对月份的双窗口 ────────────────────────────────────────────────

def test_abs_month_compare():
    """「11 月销售额比 10 月涨了多少」→ 主窗口 2026-11，对比窗口 2026-10。

    改前：两个词都不在 TIME_WORDS（那 11 个全是相对词），整体返回 None，
    state 里什么都不写，模型只能自由发挥。
    """
    hit = parse_time("11 月销售额比 10 月涨了多少", AS_OF)

    assert hit is not None, "绝对月份必须能解析，不能整体落空"
    assert hit["month_key"] == "2026-11", "无年份时取 as_of 所在年"
    assert hit["compare_with"] == "2026-10", "对比窗口必须写入既有字段 compare_with"
    assert hit["granularity"] == "month"
    # 单测不校验 end 是否被截断（as_of=12-08 不在 11 月，故取整月）
    assert (hit["start"], hit["end"]) == (20261101, 20261130)


def test_abs_month_with_year_compare():
    """「2026 年 11 月」显式年份要被吃掉，不能把「2026」当成额外的时间指称。"""
    hit = parse_time("2026 年 11 月销售额比 10 月", AS_OF)

    assert hit is not None
    assert hit["month_key"] == "2026-11"
    assert hit["compare_with"] == "2026-10"


# ── 断言 2：相对词的双窗口 ──────────────────────────────────────────────────

def test_week_compare():
    """「本周销售额比上周增长了多少」→ W50 对 W49。

    注意：C19 的 as_of 是 20261206（周日，W49），故当时主窗口是 W49、对比 W48。
    这条测试用 12-08，两个窗口都随 as_of 平移——测的是换算关系，不是具体周号。
    """
    hit = parse_time("本周销售额比上周增长了多少", AS_OF)

    assert hit is not None
    assert hit["week_key"] == "2026-W50"
    assert hit["compare_with"] == "2026-W49", "对比窗口格式必须与 granularity 一致"


# ── 断言 3：没有比较意图时不得多写 compare_with ─────────────────────────────

def test_single_window_has_no_compare():
    """「2026 年 11 月全国销售额」是纯查询，compare_with 必须为 None。

    这条守 36 条基线：一旦无比较意图也写 compare_with，
    `add_extra_context` 会去查数据边界并注入新段落，prompt 全变。
    """
    hit = parse_time("2026 年 11 月全国销售额", AS_OF)

    assert hit is not None
    assert hit["month_key"] == "2026-11"
    assert hit["compare_with"] is None


def test_ratio_word_not_treated_as_compare():
    """「占」+「比」是比例不是比较：「本月各品类销售占比」不得被判成双窗口。

    「比」在中文里两种用法都常见：占比 / 比例 / 比重 / 百分比。
    若不排除，这类问句会凭空多出一个对比窗口。
    """
    assert parse_time("本月各品类销售占比", AS_OF)["compare_with"] is None
    assert parse_time("本月销售额占上月比例", AS_OF)["compare_with"] is None


# ── 断言 4：_range() 返回全部键（守静默失败点）──────────────────────────────

def test_range_returns_all_keys():
    """`_range()` 必须显式给全部 7 个键，缺一个就 KeyError。

    `add_extra_context._time_section` 用下标访问 `time_range['start']`、
    `['week_key']`、`['month_key']`、`['year_key']`，不是 `.get()`。
    这类漏键不会在赋值处报错，只在读取处炸——且发生在 LLM 调用之前，
    表现为整个请求 500，排查成本极高。
    """
    hit = _range("month", date(2026, 11, 1), date(2026, 11, 30))

    expected = {"granularity", "week_key", "month_key", "year_key", "start", "end", "compare_with"}
    assert set(hit.keys()) == expected, f"键集合不符，缺：{expected - set(hit.keys())}"
    assert hit["week_key"] is None
    assert hit["month_key"] is None
    assert hit["year_key"] is None
    assert hit["compare_with"] is None


def test_expand_key_roundtrip():
    """时间键 → 日期区间，与 `_key_of` 互逆；无法识别的键返回 None 不抛错。"""
    assert expand_key("2026-11") == (20261101, 20261130)
    assert expand_key("2026-W49") == (20261130, 20261206)
    assert expand_key("2026") == (20260101, 20261231)
    assert expand_key(None) is None
    assert expand_key("bogus") is None
    assert expand_key("2026-13") is None, "13 月要返回 None，不能让 date() 抛错"
