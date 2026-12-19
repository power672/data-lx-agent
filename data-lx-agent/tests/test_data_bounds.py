"""数据边界与对比拦截单测（`analytics-period-compare` 第 1 步）

背景（要修的那个错）：
「11 月销售额比 10 月涨了多少」实测返回
nov_gmv=32,022,622.69 / oct_gmv=0.00 / growth_amount=32,022,622.69，
即"涨了 3202 万"。真相是 10 月**根本没有数据**（`dim_date` 无 2026-10 行，
`ads_store_month` 查 `'2026-10'` 返回 None 而非 0）。
链路里没有任何东西能区分"这个窗口是 0"与"这个窗口不存在"。

本文件守四条行为：
1. 对比窗口整段无数据 → 写 clarify，且文案要能指导用户改问法（断言 5）
2. 对比窗口有数据 → 不拦，且 scope_hint 里带上数据边界（断言 6）
3. 无 compare_with → 不查库、不 clarify（断言 7）——这条守 36 条基线
4. 边界查询失败 → 放行，不能因基础设施问题阻断本来能答的问题（断言 8）

用桩 repository，不启服务、不连库：`_check_compare_window` 与
`build_scope_hint` 都是可直接调用的纯函数（后者只拼字符串）。
"""

import asyncio

from app.agent.nodes.add_extra_context import (
    _check_compare_window,
    _unmeasurable_clarify,
    build_scope_hint,
)

# 实测边界：dws_store_day / fact_order / dim_date 三者一致
BOUNDS = {"min": "20261109", "max": "20261208"}


class _StubRepo:
    """最小桩：只实现被调用的两个方法。

    `month_rows` 里没列出的月份一律当「无数据」，与实测一致：
    2026-10 零行，2026-11 有 22 行（11-09 ~ 11-30），2026-12 有 8 行。
    """

    def __init__(self, bounds=BOUNDS, month_rows=None, boom=False):
        self._bounds = bounds
        self._month_rows = month_rows if month_rows is not None else {"2026-11": 22, "2026-12": 8}
        self._boom = boom
        self.calls = []

    async def fetch_data_bounds(self):
        self.calls.append("bounds")
        if self._boom:
            raise RuntimeError("dw 不可用")
        return self._bounds

    async def fetch_month_rows(self, month_key):
        self.calls.append(f"month:{month_key}")
        if self._boom:
            raise RuntimeError("dw 不可用")
        return self._month_rows.get(month_key, 0)


def _run(coro):
    return asyncio.run(coro)


def _tr(**over):
    """构造 time_range，默认是「11 月对 10 月」。"""
    base = {
        "granularity": "month",
        "week_key": None,
        "month_key": "2026-11",
        "year_key": None,
        "start": 20261101,
        "end": 20261130,
        "compare_with": "2026-10",
    }
    base.update(over)
    return base


# ── 断言 5：对比窗口完全不在数据范围 → clarify ───────────────────────────────

def test_out_of_range_compare_asks_back():
    """10 月零行 → 必须反问，文案含「没有数据」并给出可用范围。"""
    blocked = _run(_check_compare_window(_tr(), _StubRepo()))

    assert blocked, "对比窗口无数据时必须拦下，不能交给模型自由发挥"
    assert "clarify" in blocked
    msg = blocked["clarify"]
    assert "没有数据" in msg, f"文案必须直说没有数据，实际：{msg}"
    assert "2026 年 10 月" in msg, "文案要指明是哪个窗口没有数据"
    assert "20261109" in msg and "20261208" in msg, "文案要给出实际可用的范围，否则用户无从改问"


def test_clarify_without_bounds_still_actionable():
    """边界也查不到时，文案会退化为不含范围——但必须仍说清"没有数据"。"""
    msg = _unmeasurable_clarify("2026-10", None)

    assert "没有数据" in msg
    assert "2026 年 10 月" in msg


# ── 断言 6：对比窗口在范围内 → 不拦，且注入数据边界 ──────────────────────────

def test_in_range_compare_passes_and_injects_bounds():
    """「11 月对 12 月」两侧都有数据 → 放行，且 scope_hint 含边界段。"""
    tr = _tr(compare_with="2026-12")
    repo = _StubRepo()

    assert _run(_check_compare_window(tr, repo)) == {}, "两侧有数据时不得拦截"

    hint = build_scope_hint(None, tr, repo._bounds)
    assert "数据边界" in hint
    assert "20261109" in hint and "20261208" in hint
    assert "对比窗口：2026-12" in hint, "有对比意图时必须显式告诉模型对比哪个窗口"


# ── 断言 7：无 compare_with → 不查库、不 clarify（守 36 条基线）───────────────

def test_no_compare_does_not_touch_db():
    """无对比意图时不得发起任何查询——这是 36 条基线 prompt 不变的前提。"""
    repo = _StubRepo()

    assert _run(_check_compare_window(_tr(compare_with=None), repo)) == {}
    assert repo.calls == [], f"无对比意图不应查库，实际调用：{repo.calls}"

    hint = build_scope_hint(None, _tr(compare_with=None), None)
    assert "数据边界" not in hint, "无对比意图不得注入边界段"
    assert "对比窗口" not in hint


def test_no_time_range_is_safe():
    """time_range 为 None（未识别时间）时不得抛错。"""
    assert _run(_check_compare_window(None, _StubRepo())) == {}


# ── 断言 8：查询失败 → 放行（不因 infra 故障阻断可答问题）────────────────────

def test_db_failure_does_not_block():
    """dw 查询异常时必须放行——宁可让模型答，也不要让整个请求变 clarify。"""
    repo = _StubRepo(boom=True)

    assert _run(_check_compare_window(_tr(), repo)) == {}


def test_unknown_month_rows_does_not_block():
    """月表不可用（返回 None）时是"未知"而非"无数据"，必须放行。

    这里守一个具体的坑：`fetch_month_rows` 用 None 表示查询失败，
    而 None 在布尔上下文里是假值，容易被写成 `if not rows: 拦` ——
    那会把 dw 抖动误判成"这个月没数据"。
    """
    class _NoneRepo(_StubRepo):
        """`fetch_month_rows` 返回 None，模拟月表不可用。"""

        async def fetch_month_rows(self, month_key):
            return None

    assert _run(_check_compare_window(_tr(), _NoneRepo())) == {}


def test_bad_key_does_not_block():
    """无法换算的时间键（如 '2026-13'）放行，不让脏数据变成拦截。"""
    assert _run(_check_compare_window(_tr(compare_with="2026-13"), _StubRepo())) == {}


# ── 断言 9：对比窗口的过滤写法必须唯一正确 ──────────────────────────────────

def test_compare_hint_uses_matching_key_type():
    """周窗口只能给 week_key，月窗口只能给 month_key。

    改前这段写的是「月用 month_key='X'，周用 week_key='X'」把两种都列出来，
    周窗口时会出现「月用 month_key='2026-W49'」——键的形态与字段不匹配，
    模型照抄就是恒假条件。
    """
    week = build_scope_hint(None, _tr(
        granularity="week", week_key="2026-W50", month_key=None,
        start=20261207, end=20261208, compare_with="2026-W49",
    ), None)
    assert "对比窗口用 week_key='2026-W49'" in week
    assert "month_key='2026-W49'" not in week, "周窗口不得给出 month_key 写法"

    month = build_scope_hint(None, _tr(compare_with="2026-12"), None)
    assert "对比窗口用 month_key='2026-12'" in month
    assert "week_key='2026-12'" not in month, "月窗口不得给出 week_key 写法"
