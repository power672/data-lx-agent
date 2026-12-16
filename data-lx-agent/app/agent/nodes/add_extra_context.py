"""附加上下文节点（add_extra_context）

补充时间信息（日期/星期/季度）与数据库环境信息（方言/版本），
并把语义槽解析结果（org_scope / time_range）拼成 scope_hint，
供 SQL 生成节点参考（design §3）。

**日期写法模板恒定输出**（2026-12-16 起）：即使 `time_range` 未命中，
也给出 `date_id` / `month_key` / `week_key` 的类型与示例。
原因见 `_time_template` 的 docstring——缺正向模板，
模型会把 `date_id` 写成 `'2026-11-01'` 这种恒假的比较。
"""

from datetime import datetime

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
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


def _time_section(time_range: dict | None) -> str:
    """日期写法模板（始终）+ 命中时的具体范围（条件）。

    改前：只在 `time_range` 存在时输出，且只给范围不给写法。
    改后：模板恒定输出，范围追加在后——顺序是先「怎么写」再「写什么」。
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

    return "\n\n".join(parts)


def build_scope_hint(org_scope, time_range) -> str:
    """组织段可选，日期写法模板恒在——返回空串的情况已不存在。

    改前「两段都未识别时返回空串」；改后日期模板恒定输出，
    故本函数**永不返回空串**。`add_extra_context` 里的
    「scope_hint 是否为空」日志仍保留，用于观察组织段是否命中。
    """
    sections = [_time_section(time_range)]
    if org_scope:
        sections.insert(0, _org_section(org_scope))
    return "\n\n".join(sections)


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

    # 3. 语义槽注入文本（未识别时段落为空，行为与变更前一致）
    scope_hint = build_scope_hint(state.get("org_scope"), state.get("time_range"))

    logger.info(
        "附加上下文：日期信息 {}，数据库信息 {}，scope_hint 是否为空 {}",
        date_info,
        db_info,
        not scope_hint,
    )
    return {"date_info": date_info, "db_info": db_info, "scope_hint": scope_hint}
