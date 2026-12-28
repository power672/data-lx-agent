"""SQL 生成节点（generate_sql）

LLM 根据用户问题 + 过滤后的表/指标 + 时间/数据库信息，生成只读 SQL。
"""

import yaml
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_utils import extract_sql
from app.agent.state import DataAgentState, format_chat_history
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt

# 分母是「天数」时必须提醒模型用 COUNT(DISTINCT date_id) 的那句话。
#
# 只在**条件成立时**加，不是每条指标都挂：24 个指标里只有 2 条命中
# （`store_daily_avg_gmv` / `sales_per_sqm`）。若所有指标都挂一条，
# 模型会把它当模板噪音开始忽略——警告的价值在于「它很少出现」。
#
# 刻意**不举具体数字**（曾写「不得写成 30」）。30 是这条数据里 11 月的
# 日历天数，也是 C27 历史上真写过的那个常数——把真数写在 prompt 里，
# 哪怕是反例，也等于给模型一个可抄的素材（strip-volatile-numbers）。
_DATE_DENOMINATOR_WARNING = (
    "⚠️ 分母的「天数」必须用 COUNT(DISTINCT date_id)，"
    "不得写成日历天数的常数或 DAY(LAST_DAY(...))"
)


def _needs_date_warning(formula: str) -> bool:
    """formula 是否「按天数算分母」：既用了 COUNT(DISTINCT ...) 又提到日期列。

    两个条件都要满足。只看 `COUNT(DISTINCT` 会把 AOV / 连带率 / 会员渗透率
    也算进来（它们按订单或会员去重，与天数无关）；只看 `date` 又会把
    `ytd`（`WHERE date_id BETWEEN ...`，无 COUNT）算进来。
    """
    low = formula.lower()
    return "count(distinct" in low and "date" in low


def format_metric_infos(metric_infos: list[dict]) -> str:
    """把 metric_infos 渲染成「名称 + 说明 + 口径」的文本块（供给 prompt）。

    为什么不直接 `yaml.dump`（原来的写法）：YAML 会把 5 个键平铺成一段，
    口径（formula）混在 relevant_columns / alias 里，模型读不出「这是公式」。
    这里按「一条指标三行」的固定形状输出，让公式自成一行。

    `formula` 是后加的键（见 `MetricInfoState`）：**没有就不输出「口径：」那行**，
    不写 `口径：None`——模型会把字面 None 当成一个值去抄。
    """
    if not metric_infos:
        return "（无）"

    blocks: list[str] = []
    for metric in metric_infos:
        lines = [f"- {metric['name']}"]
        description = (metric.get("description") or "").strip()
        if description:
            lines.append(f"说明：{description}")
        formula = (metric.get("formula") or "").strip()
        if formula:
            lines.append(f"口径：{formula}")
            if _needs_date_warning(formula):
                lines.append(_DATE_DENOMINATOR_WARNING)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


async def generate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """生成 SQL。"""
    writer = runtime.stream_writer
    writer({"stage": "生成SQL"})

    query = state["query"]
    table_infos = state["table_infos"]
    metric_infos = state["metric_infos"]
    date_info = state["date_info"]
    db_info = state["db_info"]
    chat_history_text = format_chat_history(state.get("chat_history", []))

    llm = runtime.context["llm"]
    prompt = PromptTemplate(
        template=load_prompt("generate_sql"),
        input_variables=[
            "query", "chat_history", "table_infos", "metric_infos", "date_info", "db_info",
            "scope_hint",
        ],
    )
    # SQL 是纯文本，用字符串解析器（非 JSON）
    chain = prompt | llm | StrOutputParser()
    result = await chain.ainvoke({
        "query": query,
        "chat_history": chat_history_text,
        "table_infos": yaml.dump(table_infos, allow_unicode=True, sort_keys=False),
        "metric_infos": format_metric_infos(metric_infos),
        "date_info": yaml.dump(date_info, allow_unicode=True, sort_keys=False),
        "db_info": yaml.dump(db_info, allow_unicode=True, sort_keys=False),
        "scope_hint": state.get("scope_hint", ""),
    })

    # 提取纯净 SQL（剥离 Markdown + 前置废话，防 LLM 输出干扰）
    sql = extract_sql(result)

    logger.info("生成的 SQL 语句：\n{}", sql)
    # 推送 SQL 流式事件，供前端「查看底层执行 SQL」区域展示
    writer({"sql": sql})
    return {"sql": sql}
