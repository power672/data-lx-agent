"""附加上下文节点（add_extra_context）

补充时间信息（日期/星期/季度）与数据库环境信息（方言/版本），
并把语义槽解析结果（org_scope / time_range）拼成 scope_hint，
供 SQL 生成节点参考（design §3）。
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


def _time_section(time_range: dict) -> str:
    """时间段：优先给出 dim_date 的键；day 粒度无键时退回闭区间。"""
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
    return f"{head}\n{hint}"


def build_scope_hint(org_scope, time_range) -> str:
    """两段都未识别时返回空串；只识别一段则只出现该段。"""
    sections = []
    if org_scope:
        sections.append(_org_section(org_scope))
    if time_range:
        sections.append(_time_section(time_range))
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
