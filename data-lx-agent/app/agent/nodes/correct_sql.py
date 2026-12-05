"""SQL 修正节点（correct_sql，约束 L4 核心）

校验失败后由 LLM 修正 SQL，并累加重试计数。
重试次数达到上限（MAX_SQL_RETRY）时抛异常终止，防止死循环。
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

# 约束 L4：SQL 纠错最大重试次数
MAX_SQL_RETRY = 3


async def correct_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """修正 SQL 并累加重试计数。"""
    writer = runtime.stream_writer
    writer({"stage": "SQL修正"})

    retry_count = state.get("retry_count", 0)

    # 防御：已达重试上限，抛异常终止（约束 L4）
    if retry_count >= MAX_SQL_RETRY:
        raise RuntimeError(
            f"SQL 纠错重试次数已达上限（{MAX_SQL_RETRY}），终止执行"
        )

    query = state["query"]
    table_infos = state["table_infos"]
    metric_infos = state["metric_infos"]
    date_info = state["date_info"]
    db_info = state["db_info"]
    sql = state["sql"]
    error = state["error"]
    chat_history_text = format_chat_history(state.get("chat_history", []))

    llm = runtime.context["llm"]
    prompt = PromptTemplate(
        template=load_prompt("correct_sql"),
        input_variables=[
            "query", "chat_history", "table_infos", "metric_infos", "date_info", "db_info", "sql", "error",
        ],
    )
    chain = prompt | llm | StrOutputParser()
    result = await chain.ainvoke({
        "query": query,
        "chat_history": chat_history_text,
        "table_infos": yaml.dump(table_infos, allow_unicode=True, sort_keys=False),
        "metric_infos": yaml.dump(metric_infos, allow_unicode=True, sort_keys=False),
        "date_info": yaml.dump(date_info, allow_unicode=True, sort_keys=False),
        "db_info": yaml.dump(db_info, allow_unicode=True, sort_keys=False),
        "sql": sql,
        "error": error,
    })

    # 提取纯净 SQL（剥离 Markdown + 前置废话）
    corrected_sql = extract_sql(result)

    logger.info("修正后的 SQL 语句：\n{}", corrected_sql)
    # 推送修正后的 SQL 流式事件，供前端「查看底层执行 SQL」区域展示
    writer({"sql": corrected_sql})
    # 累加重试计数
    return {"sql": corrected_sql, "retry_count": retry_count + 1}
