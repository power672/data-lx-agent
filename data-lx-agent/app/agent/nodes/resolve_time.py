"""相对时间解析节点（resolve_time）

把问句里的相对时间词（上周 / 本月 / 今年…）解析为闭区间与时间键，
供 `generate_sql` 使用 `week_key` / `month_key` / `year_key`（约束 C6）。

不调用 LLM、不查库；周一律 ISO 8601（周一至周日，跨年按 ISO）。
未识别时不写 state（行为与变更前完全一致）。

结构：`parse_time` 为纯函数，`resolve_time` 为图节点。
"""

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


def _range(granularity: str, start: date, end: date) -> TimeRangeState:
    """构造完整 TimeRangeState（未用到的键显式给 None）。"""
    return TimeRangeState(
        granularity=granularity,
        week_key=None,
        month_key=None,
        year_key=None,
        start=_ymd(start),
        end=_ymd(end),
        compare_with=None,
    )


def _parse(word: str, as_of: date) -> TimeRangeState:
    """把命中的词换算为时间范围（start/end 为 yyyyMMdd 闭区间）。"""
    if word in ("本周", "这周"):
        start = as_of - timedelta(days=as_of.isoweekday() - 1)
        hit = _range("week", start, as_of)
        hit["week_key"] = _iso_week_key(as_of)
        return hit

    if word == "上周":
        this_monday = as_of - timedelta(days=as_of.isoweekday() - 1)
        start = this_monday - timedelta(days=7)
        end = this_monday - timedelta(days=1)
        hit = _range("week", start, end)
        hit["week_key"] = _iso_week_key(start)
        return hit

    if word in ("本月", "这个月"):
        hit = _range("month", as_of.replace(day=1), as_of)
        hit["month_key"] = as_of.strftime("%Y-%m")
        return hit

    if word == "上月":
        end = as_of.replace(day=1) - timedelta(days=1)
        hit = _range("month", end.replace(day=1), end)
        hit["month_key"] = end.strftime("%Y-%m")
        return hit

    if word in ("今年", "年初至今"):
        hit = _range("year_ytd", date(as_of.year, 1, 1), as_of)
        hit["year_key"] = as_of.year
        return hit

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
    hit = _range("year_ytd", date(last_year, 1, 1), same_day)
    hit["year_key"] = last_year
    return hit


def parse_time(query: str, as_of: date) -> TimeRangeState | None:
    """按词表匹配问句并换算时间范围；未命中返回 None。"""
    for word in TIME_WORDS:
        if word in query:
            return _parse(word, as_of)
    return None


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
    logger.info("识别时间范围：{} ~ {}（{} {}）", hit["start"], hit["end"], hit["granularity"], key)
    return {"time_range": hit}
