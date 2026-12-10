"""指标召回节点（recall_metric）

LLM 扩展关键词 → 向量化 → Qdrant 向量召回指标信息。
多关键字并发召回（asyncio.gather），按指标 id 去重。
"""

import asyncio

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant
from app.prompt.prompt_loader import load_prompt


async def _recall_one_keyword(keyword: str, runtime: Runtime[DataAgentContext]) -> list[MetricInfoQdrant]:
    """单个关键字的向量化 + 召回。"""
    embedding_client = runtime.context["embedding_client"]
    metric_qdrant_repository = runtime.context["metric_qdrant_repository"]
    embedding = await embedding_client.aembed_query(keyword)
    return await metric_qdrant_repository.search(embedding)


async def recall_metric(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回指标信息。"""
    writer = runtime.stream_writer
    try:
        writer({"stage": "召回指标数据"})

        query = state["query"]
        keywords = state["keywords"]

        # 1. LLM 扩展关键词
        llm = runtime.context["llm"]
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_metric_recall"),
            input_variables=["query"],
        )
        chain = prompt | llm | JsonOutputParser()
        llm_result = await chain.ainvoke({"query": query})
        if not isinstance(llm_result, list):
            llm_result = []

        # 2. 合并去重关键词
        merged_keywords = list(set(keywords + llm_result))

        # 3. 多关键字并发召回指标
        results = await asyncio.gather(
            *[_recall_one_keyword(k, runtime) for k in merged_keywords]
        )

        # 4. 按指标 id 去重
        retrieved_metrics_map: dict[str, MetricInfoQdrant] = {}
        for payloads in results:
            for payload in payloads:
                metric_id = payload["id"]
                if metric_id not in retrieved_metrics_map:
                    retrieved_metrics_map[metric_id] = payload

        retrieved_metrics = list(retrieved_metrics_map.values())
        logger.info("召回指标信息：{}", list(retrieved_metrics_map.keys()))
        return {"retrieved_metrics": retrieved_metrics}
    except Exception as e:
        logger.warning("指标 召回失败，已跳过：{}", e)
        writer({"stage": "指标召回失败，已跳过"})
        return {"retrieved_metrics": []}
