"""字段取值召回节点（recall_value）

LLM 扩展关键词 → ES 全文检索召回字段取值。
多关键字并发召回（asyncio.gather），按取值 id 去重。
"""

import asyncio

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.access_plan import AccessPlan
from app.agent.scope_columns import column_allowed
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

        # 5. 召回层权限过滤（M1b-2）：只保留所属列可见的取值。
        #
        # 过滤点选择说明：ValueInfoEs 自带 column_id（table.column）与 column_name，
        # 所以采用「合并结果后按所属列过滤」，而不是「ES 查询前先过滤候选列」。
        # 理由：ES 检索入口是 keyword 全文匹配，不按列过滤，
        # 查询前过滤等于要改写 ES 查询体（加 terms 过滤），
        # 而 ES 里没有敏感级别信息，得先去 meta 捞一批允许的列名再塞进查询——
        # 那会把一次检索变成「先查 meta 再查 ES」的两次往返，且列集合可能很大。
        # 节点内过滤只需一次遍历，且与 recall_column 的判据完全一致。
        allowed = (state.get("access_plan") or AccessPlan.from_identity(state.get("identity"))).allowed
        kept_values = []
        dropped_values = []
        for value in retrieved_values:
            if column_allowed(value["column_id"], allowed) and column_allowed(
                value["column_name"], allowed
            ):
                kept_values.append(value)
            else:
                dropped_values.append(value["column_id"])
        if dropped_values:
            logger.info(
                "召回层按可见性剔除取值：allowed={} dropped_columns={}",
                sorted(allowed),
                sorted(set(dropped_values)),
            )

        return {"retrieved_values": kept_values}
    except Exception as e:
        logger.warning("取值 召回失败，已跳过：{}", e)
        writer({"stage": "取值召回失败，已跳过"})
        return {"retrieved_values": []}
