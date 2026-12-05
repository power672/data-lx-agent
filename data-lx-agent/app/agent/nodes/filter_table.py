"""表过滤节点（filter_table）

LLM 根据用户问题过滤候选表与字段，保留真正相关的表/字段。
"""

import yaml
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt


async def filter_table(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """过滤表与字段。"""
    writer = runtime.stream_writer
    writer({"stage": "按需过滤表"})

    query = state["query"]
    table_infos = state["table_infos"]

    # 1. LLM 过滤（YAML 序列化，allow_unicode + 不排序，最清晰）
    llm = runtime.context["llm"]
    prompt = PromptTemplate(
        template=load_prompt("filter_table_info"),
        input_variables=["query", "table_infos"],
    )
    chain = prompt | llm | JsonOutputParser()
    result = await chain.ainvoke({
        "query": query,
        "table_infos": yaml.dump(table_infos, allow_unicode=True, sort_keys=False),
    })

    # 防御：result 应为 {表名: [字段名, ...]}
    if not isinstance(result, dict):
        logger.warning("filter_table 返回结构异常：{}", type(result))
        return {"table_infos": table_infos}

    # 2. 按 LLM 结果过滤表与字段（浅拷贝遍历移除）
    for table_info in table_infos[:]:
        if table_info["name"] not in result:
            table_infos.remove(table_info)
        else:
            selected_columns = result[table_info["name"]]
            for column in table_info["columns"][:]:
                if column["name"] not in selected_columns:
                    table_info["columns"].remove(column)

    logger.info("过滤后的表信息：{}", [t["name"] for t in table_infos])
    return {"table_infos": table_infos}
