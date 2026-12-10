"""字段取值召回节点（recall_value）

LLM 扩展关键词 → ES 全文检索召回字段取值。
多关键字并发召回（asyncio.gather），按取值 id 去重。
"""

import asyncio

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.models.es.value_info_es import ValueInfoEs
from app.prompt.prompt_loader import load_prompt


async def _recall_one_keyword(keyword: str, runtime: Runtime[DataAgentContext]) -> list[ValueInfoEs]:
    """单个关键字的 ES 全文召回。"""
    value_es_repository = runtime.context["value_es_repository"]
    return await value_es_repository.search(keyword)


async def recall_value(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回字段取值信息。"""
    writer = runtime.stream_writer
    try:
        writer({"stage": "获取字段实际取值"})

        query = state["query"]
        keywords = state["keywords"]

        # 1. LLM 扩展关键词
        llm = runtime.context["llm"]
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_value_recall"),
            input_variables=["query"],
        )
        chain = prompt | llm | JsonOutputParser()
        llm_result = await chain.ainvoke({"query": query})
        if not isinstance(llm_result, list):
            llm_result = []

        # 2. 合并去重关键词
        merged_keywords = list(set(keywords + llm_result))

        # 3. 多关键字并发召回取值
        results = await asyncio.gather(
            *[_recall_one_keyword(k, runtime) for k in merged_keywords]
        )

        # 4. 按取值 id 去重
        values_map: dict[str, ValueInfoEs] = {}
        for values in results:
            for value in values:
                value_id = value["id"]
                if value_id not in values_map:
                    values_map[value_id] = value

        retrieved_values = list(values_map.values())
        logger.info("召回字段取值：{}", list(values_map.keys()))
        return {"retrieved_values": retrieved_values}
    except Exception as e:
        logger.warning("取值 召回失败，已跳过：{}", e)
        writer({"stage": "取值召回失败，已跳过"})
        return {"retrieved_values": []}
