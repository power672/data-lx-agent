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
        "metric_infos": yaml.dump(metric_infos, allow_unicode=True, sort_keys=False),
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
