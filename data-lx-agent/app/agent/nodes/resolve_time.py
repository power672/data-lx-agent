"""相对时间解析节点（resolve_time）

把问句里的相对时间词（上周 / 本月 / 今年…）解析为闭区间与时间键，
供 `generate_sql` 使用 `week_key` / `month_key` / `year_key`（约束 C6）。

不调用 LLM、不查库；周一律 ISO 8601（周一至周日，跨年按 ISO）。
未识别时不写 state（行为与变更前完全一致）。

2026-12-18 增补（`analytics-period-compare`）：
- 绝对月份：「2026 年 11 月」「11 月」（无年份取 `as_of` 所在年）
- 双窗口：「A 比 B」「A 相比 B」「A 与 B 相比」→ 主窗口照旧写 start/end/key，
  对比窗口写既有字段 `compare_with`（格式与 granularity 一致：
  月 `'2026-10'`，周 `'2026-W48'`，年 `'2025'`）
- 任一侧解析失败即退回单窗口原逻辑，绝不写半对的双窗口

已知局限（未在本变更范围内）：无「去年 11 月」这类「相对年份 + 绝对月」的组合，
「11 月」一律取 `as_of` 年。

结构：`parse_time` 为纯函数，`resolve_time` 为图节点。
"""

import calendar
import re
from datetime import date, datetime, timedelta

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState, TimeRangeState
from app.core.log import logger

# 首版 11 个词（8 个语义），按长度降序匹配，避免「最近7天」被「最近」类前缀抢走
TIME_WORDS = sorted(
    [
        "年初至今",
        "去年同期",
        "最近30天",
        "最近7天",
        "这个月",
        "本周",
        "这周",
        "上周",
        "本月",
        "上月",
        "今年",
    ],
    key=len,
    reverse=True,
)


def _ymd(d: date) -> int:
    return int(d.strftime("%Y%m%d"))


def _iso_week_key(d: date) -> str:
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _range(granularity: str, start: date, end: date, **over) -> TimeRangeState:
    """构造完整 TimeRangeState（未用到的键显式给 None）。

    2026-12-18：`over` 用于就地写入 week_key / month_key / year_key / compare_with。
    改动要点：**这里必须把所有键都列全**。`add_extra_context._time_section`
    用下标访问 `time_range['start']`、`time_range['week_key']` 等，
    漏一个键即 KeyError —— 属静默失败点（单测 4 专门守这条）。
    """
    hit = TimeRangeState(
        granularity=granularity,
        week_key=None,
        month_key=None,
        year_key=None,
        start=_ymd(start),
        end=_ymd(end),
        compare_with=None,
    )
    hit.update(over)
    return hit


# 绝对月份：「2026 年 11 月」「11 月」（年份可省，省则取 as_of 年）。
# 只认「数字 + 月」，不会误吃「本月」「上个月」（后者中间有「个」）。
_ABS_MONTH_RE = re.compile(r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月")


def _parse_abs_month(m: re.Match, as_of: date) -> TimeRangeState | None:
    """绝对月份 → 整月闭区间；落在 as_of 当月时截到 as_of（与「本月」同口径）。"""
    month = int(m.group(2))
    if not 1 <= month <= 12:
        return None
    year = int(m.group(1)) if m.group(1) else as_of.year
    try:
        first = date(year, month, 1)
    except ValueError:  # 年份越界（如 0000 年）
        return None
    last = date(year, month, calendar.monthrange(year, month)[1])
    if (year, month) == (as_of.year, as_of.month):
        last = min(last, as_of)
    return _range("month", first, last, month_key=f"{year:04d}-{month:02d}")


def _parse(word: str, as_of: date) -> TimeRangeState:
    """把命中的词换算为时间范围（start/end 为 yyyyMMdd 闭区间）。"""
    if word in ("本周", "这周"):
        start = as_of - timedelta(days=as_of.isoweekday() - 1)
        return _range("week", start, as_of, week_key=_iso_week_key(as_of))

    if word == "上周":
        this_monday = as_of - timedelta(days=as_of.isoweekday() - 1)
        start = this_monday - timedelta(days=7)
        end = this_monday - timedelta(days=1)
        return _range("week", start, end, week_key=_iso_week_key(start))

    if word in ("本月", "这个月"):
        return _range("month", as_of.replace(day=1), as_of, month_key=as_of.strftime("%Y-%m"))

    if word == "上月":
        end = as_of.replace(day=1) - timedelta(days=1)
        return _range("month", end.replace(day=1), end, month_key=end.strftime("%Y-%m"))

    if word in ("今年", "年初至今"):
        return _range("year_ytd", date(as_of.year, 1, 1), as_of, year_key=as_of.year)

    if word == "最近7天":
        return _range("day", as_of - timedelta(days=6), as_of)

    if word == "最近30天":
        return _range("day", as_of - timedelta(days=29), as_of)

    # 去年同期：首版只做提示，不注入硬约束
    last_year = as_of.year - 1
    try:
        same_day = as_of.replace(year=last_year)
    except ValueError:  # 2 月 29 日 → 2 月 28 日
        same_day = as_of.replace(year=last_year, day=28)
    return _range("year_ytd", date(last_year, 1, 1), same_day, year_key=last_year)


def _has_compare_intent(query: str) -> bool:
    """问句是否在表达「比较」而非「比例」。

    「比」在中文里两种用法都常见，必须排除 `占比 / 比例 / 比重 / 百分比`，
    否则「各品类销售占比」会被误判成双窗口。
    """
    if "对比" in query or "相比" in query or "vs" in query.lower():
        return True
    for m in re.finditer("比", query):
        i = m.start()
        prev = query[i - 1] if i > 0 else ""
        nxt = query[i + 1] if i + 1 < len(query) else ""
        if nxt in ("例", "重", "分") or prev == "占":
            continue
        return True
    return False


def _key_of(tr: dict) -> str | None:
    """取一个窗口的时间键（周 > 月 > 年）；日粒度窗口无键，返回 None。"""
    if tr.get("week_key"):
        return tr["week_key"]
    if tr.get("month_key"):
        return tr["month_key"]
    if tr.get("year_key"):
        return str(tr["year_key"])
    return None


def expand_key(key: str | None) -> tuple[int, int] | None:
    """时间键 → (start, end) 闭区间，与 `_key_of` 互逆。

    供 `add_extra_context` 判「对比窗口有没有数据」用（避免两处各写一套换算）。
    """
    if not key:
        return None
    m = re.fullmatch(r"(\d{4})-W(\d{2})", key)
    if m:
        try:
            d = date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
        except ValueError:
            return None
        return _ymd(d), _ymd(d + timedelta(days=6))
    m = re.fullmatch(r"(\d{4})-(\d{2})", key)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if not 1 <= month <= 12:
            return None
        return _ymd(date(year, month, 1)), _ymd(date(year, month, calendar.monthrange(year, month)[1]))
    m = re.fullmatch(r"(\d{4})", key)
    if m:
        year = int(m.group(1))
        return _ymd(date(year, 1, 1)), _ymd(date(year, 12, 31))
    return None


def _scan_mentions(query: str, as_of: date) -> list[tuple[int, TimeRangeState]]:
    """从左到右扫出问句里所有时间指称，返回 [(位置, 时间范围)]。

    先扫绝对月份、再按词表长度降序扫相对词，被占用的区间跳过 ——
    这样「2026 年 11 月」不会被重复算成「11 月」，长短词也不会互相抢。
    """
    spans: list[tuple[int, int, TimeRangeState]] = []
    taken: list[tuple[int, int]] = []

    for m in _ABS_MONTH_RE.finditer(query):
        st = _parse_abs_month(m, as_of)
        if st is None:
            continue
        spans.append((m.start(), m.end(), st))
        taken.append((m.start(), m.end()))

    for word in TIME_WORDS:  # 已按长度降序
        for m in re.finditer(re.escape(word), query):
            if any(not (m.end() <= s or m.start() >= e) for s, e in taken):
                continue
            spans.append((m.start(), m.end(), _parse(word, as_of)))
            taken.append((m.start(), m.end()))

    spans.sort(key=lambda x: x[0])
    return [(start, st) for start, _, st in spans]


def parse_time(query: str, as_of: date) -> TimeRangeState | None:
    """扫出时间指称并换算；未命中返回 None。

    单窗口：沿用原逻辑（第一个命中的时间指称）。
    双窗口：问句表达比较且扫出 ≥2 个时间指称时，第一个为主窗口，
    第二个写入 `compare_with`；任一侧取不到时间键（如日粒度）则退回单窗口。
    """
    mentions = _scan_mentions(query, as_of)
    if not mentions:
        return None

    main = dict(mentions[0][1])
    if len(mentions) >= 2 and _has_compare_intent(query):
        cmp_key = _key_of(mentions[1][1])
        if cmp_key:
            main["compare_with"] = cmp_key
    return main


def _coerce_as_of(value: str | None) -> date:
    """as_of 为 'yyyyMMdd' 字符串；缺省用服务端时钟，格式错直接抛 ValueError。"""
    if not value:
        return date.today()
    return datetime.strptime(value.strip(), "%Y%m%d").date()


async def resolve_time(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """识别问句中的相对时间，写入 time_range。"""
    writer = runtime.stream_writer
    writer({"stage": "识别时间范围"})

    as_of = _coerce_as_of(state.get("as_of"))
    hit = parse_time(state["query"], as_of)

    if not hit:
        logger.info("未识别时间范围：query={}", state["query"])
        writer({"stage": "未识别时间范围"})
        return {}

    key = hit["week_key"] or hit["month_key"] or hit["year_key"] or ""
    cmp_key = hit.get("compare_with")
    if cmp_key:
        logger.info(
            "识别时间范围（含对比）：{} ~ {}（{} {}）对比 {}",
            hit["start"], hit["end"], hit["granularity"], key, cmp_key,
        )
        writer({"stage": f"识别对比窗口：{cmp_key}"})
    else:
        logger.info("识别时间范围：{} ~ {}（{} {}）", hit["start"], hit["end"], hit["granularity"], key)
    return {"time_range": hit}
