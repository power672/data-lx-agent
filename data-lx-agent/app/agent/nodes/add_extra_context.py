"""附加上下文节点（add_extra_context）

补充时间信息（日期/星期/季度）与数据库环境信息（方言/版本），
并把语义槽解析结果（org_scope / time_range）拼成 scope_hint，
供 SQL 生成节点参考（design §3）。

**日期写法模板恒定输出**（2026-12-16 起）：即使 `time_range` 未命中，
也给出 `date_id` / `month_key` / `week_key` 的类型与示例。
原因见 `_time_template` 的 docstring——缺正向模板，
模型会把 `date_id` 写成 `'2026-11-01'` 这种恒假的比较。

**对比窗口可测性闸门**（2026-12-18 起，`analytics-period-compare`）：
当 `time_range.compare_with` 存在时，先查数据边界确认对比窗口里**有数据**，
没有就写 `clarify` 反问，不让模型凭空对 0 做减法。
闸门放在本节点而非新节点：`route_after_extra_context` 已经是
`if clarify → END`（`graph.py:64-71`），写入即生效，无需改图。
"""

import re
from datetime import datetime

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.dimension_map import dimension_section
from app.agent.nodes.resolve_time import expand_key
from app.agent.state import DataAgentState, DateInfoState
from app.core.log import logger


def _org_section(org_scope: dict) -> str:
    """组织段：把解析结果写成「路径前缀 + 禁止 parent_id」的明确指令。"""
    return (
        f"组织范围：{org_scope['org_name']}（{org_scope['org_type']}，level {org_scope['level']}）\n"
        f"门店筛选条件：JOIN dim_store s ON <事实表>.store_id = s.store_id\n"
        f"JOIN dim_org o ON s.org_id = o.org_id\n"
        f"AND o.path LIKE '{org_scope['path_prefix']}%'\n"
        f"注意：不得用 dim_org.parent_id 过滤门店。"
    )


def _time_template() -> str:
    """日期字段写法模板：**始终输出**，与是否命中时间词无关。

    为什么必须始终输出（2026-12-16，C26 两轮 NULL 的根因）：
      "2026 年 11 月" 是绝对时间，`resolve_time.TIME_WORDS` 的 11 个
      相对词一个都不命中 → 本段整段不出现 → 模型没有任何日期写法示例
      → 自己编成 `date_id >= '2026-11-01'`。而 `date_id` 是 INT，
      MySQL 把它转成 2026，条件恒假，返回 0 行 / NULL。
      元数据里只补过否定式约束（"不得写成日期字符串"），
      缺的正是这个正向模板——「不准做什么」不能告诉模型「该做什么」。

    只给「怎么写」，不给「写什么」：范围由 `resolve_time` 负责，
    两者分层不重叠。这里**不猜范围**——as_of 是 12-09 时问「2026 年 11 月」，
    从 as_of 推会推成 12 月，比不推更糟。
    """
    return (
        "【日期字段写法】\n"
        "- date_id：INT，格式 yyyyMMdd。例：2026 年 11 月 → "
        "date_id BETWEEN 20261101 AND 20261130\n"
        "- month_key：字符串 'YYYY-MM'。例：'2026-11'\n"
        "- week_key：字符串 'YYYY-Www'。例：'2026-W49'\n"
        "注意 date_id 是整数，不要写成 '2026-11-01'。"
    )


def _fmt_key(key: str) -> str:
    """把时间键写成人话（'2026-10' → '2026 年 10 月'），用于反问文案。"""
    m = re.fullmatch(r"(\d{4})-(\d{2})", key)
    if m:
        return f"{m.group(1)} 年 {int(m.group(2))} 月"
    m = re.fullmatch(r"(\d{4})-W(\d{2})", key)
    if m:
        return f"{m.group(1)} 年第 {int(m.group(2))} 周"
    m = re.fullmatch(r"(\d{4})", key)
    if m:
        return f"{m.group(1)} 年"
    return key


def _bounds_section(bounds: dict | None) -> str:
    """数据边界段：告诉模型哪些日期**确实有数据**，避免把窗口外当 0。"""
    if not bounds or not bounds.get("min") or not bounds.get("max"):
        return ""
    lo, hi = str(bounds["min"]), str(bounds["max"])
    return (
        "【数据边界】\n"
        f"库内有数据的日期范围：{lo} ~ {hi}（含首尾）。\n"
        "该范围之外的任何时间窗口都没有数据。若问句涉及范围外的时间，"
        "不要用 0 参与计算或做差，应明确说明该区间无数据；"
        "也不要为范围外的时间自行补日期行。"
    )


def _time_section(time_range: dict | None, bounds: dict | None = None) -> str:
    """日期写法模板（始终）+ 命中时的具体范围（条件）+ 对比窗口与数据边界（条件）。

    改前：只在 `time_range` 存在时输出，且只给范围不给写法。
    改后：模板恒定输出，范围追加在后——顺序是先「怎么写」再「写什么」。

    2026-12-18：`time_range.compare_with` 存在时补一段「对比窗口」指令，
    并要求对比也走同一套键（不要用两个 date_id 区间各减一遍）。
    数据边界只在有对比意图时注入（见 `add_extra_context` 第 4 步），
    保证既有 36 条无对比意图的用例 prompt 完全不发生变化。
    """
    parts = [_time_template()]

    if time_range:
        head = f"时间范围：{time_range['granularity']}，{time_range['start']} ~ {time_range['end']}"
        keys = []
        if time_range["week_key"]:
            keys.append(f"week_key='{time_range['week_key']}'")
        if time_range["month_key"]:
            keys.append(f"month_key='{time_range['month_key']}'")
        if time_range["year_key"]:
            keys.append(f"year_key={time_range['year_key']}")

        if keys:
            hint = f"统计请用 dim_date 的对应键（{' / '.join(keys)}），不要用 date_id 区间近似。"
        else:
            hint = f"统计请用 date_id BETWEEN {time_range['start']} AND {time_range['end']}（闭区间）。"
        parts.append(f"{head}\n{hint}")

        cmp_key = time_range.get("compare_with")
        if cmp_key:
            # 按键的形态给**唯一**正确的写法。此前把两种都列出来，
            # 周窗口时会出现「月用 month_key='2026-W49'」这种自相矛盾的指令，
            # 模型可能照抄成 month_key 过滤，条件恒假。
            if re.fullmatch(r"\d{4}-W\d{2}", cmp_key):
                how = f"week_key='{cmp_key}'"
            elif re.fullmatch(r"\d{4}-\d{2}", cmp_key):
                how = f"month_key='{cmp_key}'"
            else:
                how = f"year_key={cmp_key}"
            cmp_hint = (
                f"对比窗口：{cmp_key}（{_fmt_key(cmp_key)}）\n"
                f"本次问句是**同比/环比对比**：请分别按主窗口与对比窗口各聚合一次，"
                "再在结果里给出两者的差或增长率。"
                f"对比窗口用 {how} 过滤，不要只算主窗口。"
            )
            parts.append(cmp_hint)

    bounds_text = _bounds_section(bounds)
    if bounds_text:
        parts.append(bounds_text)

    return "\n\n".join(parts)


def _dimension_metric_name(metric_infos) -> str | None:
    """取本次问句的**主指标**名，用于维度声明裁剪。

    取第一个即可：`filter_metric` 已按可见性与问句相关度排过序，
    首位就是最相关的那个。多指标同时出现（如「GMV 和订单量」）时，
    按主指标取维度是安全的——两者可切维度由事实表决定，
    当前没有任何指标声明了 metric_overrides 收窄，故结果相同。

    拿不到指标（未召回/全部被过滤）时返回 None，
    `dimensions_for(None)` 会返回全量维度，比返回空清单有用：
    空清单会让模型以为「什么都不能切」，从而放弃 GROUP BY。
    """
    for info in metric_infos or []:
        name = (info or {}).get("name")
        if name:
            return str(name)
    return None


def _fact_table_hint(table_infos) -> str | None:
    """猜本次最可能用的**事实表**，用于给精确的连接写法。

    只在能确定时才给：恰好一张 fact 表被保留时用它；
    有事实表也有维表时，取第一张 fact 表（`merge_retrieved_info`
    已把相关表排在前面）。判断不出就返回 None，退化为通用写法。
    """
    names = [str((t or {}).get("name") or "") for t in table_infos or []]
    facts = [n for n in names if n.startswith("fact_") or n.startswith("dws_") or n.startswith("ads_")]
    if not facts:
        return None
    # 明细事实表优先于汇总表：fact_ 前缀能切最多维度
    for f in facts:
        if f.startswith("fact_"):
            return f
    return facts[0]


def build_scope_hint(
    org_scope,
    time_range,
    bounds: dict | None = None,
    metric_infos=None,
    table_infos=None,
) -> str:
    """组织段可选，日期写法模板恒在——返回空串的情况已不存在。

    改前「两段都未识别时返回空串」；改后日期模板恒定输出，
    故本函数**永不返回空串**。`add_extra_context` 里的
    「scope_hint 是否为空」日志仍保留，用于观察组织段是否命中。

    `bounds` 为数据边界（见 `DWMysqlRepository.fetch_data_bounds`），
    缺省 None 时不注入——既有调用方行为不变。

    `metric_infos` / `table_infos`（2026-12-19，M4 第 2 步）：
    给了就追加【可切维度】段，缺省 None 时不追加——
    既有测试与调用方（只传前三个参数）行为完全不变。
    """
    sections = [_time_section(time_range, bounds)]
    if org_scope:
        sections.insert(0, _org_section(org_scope))
    if metric_infos is not None or table_infos is not None:
        dim_text = dimension_section(
            _dimension_metric_name(metric_infos), _fact_table_hint(table_infos)
        )
        if dim_text:
            sections.append(dim_text)
    return "\n\n".join(sections)


def _unmeasurable_clarify(cmp_key: str, bounds: dict | None) -> str:
    """对比窗口无数据时的反问文案。

    文案约定（单测 5 断言）：必须含「没有数据」，并给出**实际可用的范围**，
    让用户能据此改问法——只说「不能比」等于把问题退回去。
    """
    lo, hi = (bounds or {}).get("min"), (bounds or {}).get("max")
    window = _fmt_key(cmp_key)
    if lo and hi:
        return (
            f"数据库里 {window} 没有数据，当前有数据的时间范围是 {lo} ~ {hi}，"
            "无法计算与它的对比。请换一个范围内的对比时间，或改为只查询有数据的那个时段。"
        )
    return f"数据库里 {window} 没有数据，无法计算与它的对比。请换一个对比时间。"


async def _check_compare_window(
    time_range: dict | None, repository
) -> dict:
    """判定对比窗口是否可测；不可测时返回待写入 state 的片段（含 clarify）。

    返回 `{}` 表示放行（无对比意图，或对比窗口有数据）。
    任何一侧查询失败都不拦——宁可让模型答，也不要因基础设施问题阻断本来能答的问题。

    只拦「整段零数据」，不拦「部分覆盖」（如 `2026-11` 只有 11-09 起有数据）：
    部分覆盖在事实层面仍然可比，拦了会把「11 月 vs 12 月」这种合法问句也挡掉。
    """
    if not time_range:
        return {}
    cmp_key = time_range.get("compare_with")
    if not cmp_key:
        return {}

    span = expand_key(cmp_key)
    if span is None:
        logger.warning("对比窗口键无法换算为日期区间，跳过可测性判定：{}", cmp_key)
        return {}
    start, end = span

    try:
        if re.fullmatch(r"\d{4}-\d{2}", cmp_key) and hasattr(repository, "fetch_month_rows"):
            # 月度窗口：按月探行数，能识别「界内缺月」（MIN/MAX 边界看不出来）
            rows = await repository.fetch_month_rows(cmp_key)
            has_data = None if rows is None else rows > 0
        else:
            bounds = await repository.fetch_data_bounds()
            if not bounds or not bounds.get("min") or not bounds.get("max"):
                return {}
            has_data = not (str(end) < str(bounds["min"]) or str(start) > str(bounds["max"]))
    except Exception as exc:  # 边界查询失败不阻断主链路
        logger.warning("对比窗口可测性判定失败，放行：{} -> {}", cmp_key, exc)
        return {}

    if has_data is None:
        logger.info("对比窗口可测性未知（查询失败），放行：{}", cmp_key)
        return {}
    if has_data:
        logger.info("对比窗口可测：{}", cmp_key)
        return {}

    logger.info("对比窗口无数据，转反问：{}（{} ~ {}）", cmp_key, start, end)
    try:
        bounds = await repository.fetch_data_bounds()
    except Exception:
        bounds = None
    return {"clarify": _unmeasurable_clarify(cmp_key, bounds)}


async def add_extra_context(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """补充时间与数据库信息，并生成语义槽注入文本。"""
    writer = runtime.stream_writer
    writer({"stage": "附加辅助上下文"})

    # 1. 时间信息
    today = datetime.today()
    date_info = DateInfoState(
        date=today.strftime("%Y-%m-%d"),
        weekday=today.strftime("%A"),
        quarter=f"Q{(today.month - 1) // 3 + 1}",
    )

    # 2. 数据库环境信息
    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    db_info = await dw_mysql_repository.get_db_info()

    time_range = state.get("time_range")

    # 3. 对比窗口可测性闸门（无 compare_with 时直接返回 []，不查库）
    blocked = await _check_compare_window(time_range, dw_mysql_repository)
    if blocked:
        writer({"stage": "对比窗口无数据，需反问"})
        logger.info("附加上下文：对比窗口越界，clarify={}", blocked["clarify"])
        return {"date_info": date_info, "db_info": db_info, **blocked}

    # 4. 数据边界（有对比意图时才查，避免给 36 条基线凭空加内容）
    bounds = None
    if time_range and time_range.get("compare_with"):
        try:
            bounds = await dw_mysql_repository.fetch_data_bounds()
        except Exception as exc:
            logger.warning("读取数据边界失败，本次不注入：{}", exc)

    # 5. 语义槽注入文本（未识别时段落为空，行为与变更前一致）
    #    metric_infos / table_infos 用于【可切维度】段（M4 第 2 步）；
    #    本节点位于 filter_metric 之后，两者均已就绪。
    scope_hint = build_scope_hint(
        state.get("org_scope"),
        time_range,
        bounds,
        state.get("metric_infos"),
        state.get("table_infos"),
    )

    logger.info(
        "附加上下文：日期信息 {}，数据库信息 {}，scope_hint 是否为空 {}",
        date_info,
        db_info,
        not scope_hint,
    )
    return {"date_info": date_info, "db_info": db_info, "scope_hint": scope_hint}
