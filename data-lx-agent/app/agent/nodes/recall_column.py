"""字段召回节点（recall_column）

LLM 扩展关键词 → 向量化 → Qdrant 向量召回字段信息。
多关键字并发召回（asyncio.gather），按字段 id 去重。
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
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.prompt.prompt_loader import load_prompt


async def _recall_one_keyword(keyword: str, runtime: Runtime[DataAgentContext]) -> list[ColumnInfoQdrant]:
    """单个关键字的向量化 + 召回。"""
    embedding_client = runtime.context["embedding_client"]
    column_qdrant_repository = runtime.context["column_qdrant_repository"]
    embedding = await embedding_client.aembed_query(keyword)
    return await column_qdrant_repository.search(embedding)


async def recall_column(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回字段信息。"""
    writer = runtime.stream_writer
    try:
        writer({"stage": "获取相关列信息"})

        query = state["query"]
        keywords = state["keywords"]

        # 1. LLM 扩展关键词
        llm = runtime.context["llm"]
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_column_recall"),
            input_variables=["query"],
        )
        chain = prompt | llm | JsonOutputParser()
        llm_result = await chain.ainvoke({"query": query})
        # 防御：确保 llm_result 是列表
        if not isinstance(llm_result, list):
            llm_result = []

        # 2. 合并去重关键词
        merged_keywords = list(set(keywords + llm_result))

        # 3. 多关键字并发召回字段
        results = await asyncio.gather(
            *[_recall_one_keyword(k, runtime) for k in merged_keywords]
        )

        # 4. 按字段 id 去重
        retrieved_columns_map: dict[str, ColumnInfoQdrant] = {}
        for payloads in results:
            for payload in payloads:
                column_id = payload["id"]
                if column_id not in retrieved_columns_map:
                    retrieved_columns_map[column_id] = payload

        retrieved_columns = list(retrieved_columns_map.values())
        logger.info("召回字段信息：{}", list(retrieved_columns_map.keys()))

        # 5. 召回层权限过滤（M1b-2）：不可见列不得进入 prompt
        #    这是真实泄漏点——列一旦进了 generate_sql 的上下文，
        #    模型就可能直接生成含该列的 SQL，事后再裁只是补救。
        #    name 为裸列名（如 cost），id 为 table.column，column_allowed 两者都兼容。
        allowed = (state.get("access_plan") or AccessPlan.from_identity(state.get("identity"))).allowed
        kept = []
        dropped = []
        for column in retrieved_columns:
            if column_allowed(column["name"], allowed) and column_allowed(
                column["id"], allowed
            ):
                kept.append(column)
            else:
                dropped.append(column["id"])
        if dropped:
            logger.info("召回层按可见性剔除列：allowed={} dropped={}", sorted(allowed), dropped)

        return {"retrieved_columns": kept}
    except Exception as e:
        logger.warning("字段 召回失败，已跳过：{}", e)
        writer({"stage": "字段召回失败，已跳过"})
        return {"retrieved_columns": []}
