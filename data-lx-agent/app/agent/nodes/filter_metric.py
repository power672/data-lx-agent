"""指标过滤节点（filter_metric）

LLM 根据用户问题过滤候选指标，保留真正相关的指标。
"""

import yaml
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt


async def filter_metric(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """过滤指标。"""
    writer = runtime.stream_writer
    writer({"stage": "按需过滤指标"})

    query = state["query"]
    metric_infos = state["metric_infos"]

    # 1. LLM 过滤（YAML 序列化）
    llm = runtime.context["llm"]
    prompt = PromptTemplate(
        template=load_prompt("filter_metric_info"),
        input_variables=["query", "metric_infos"],
    )
    chain = prompt | llm | JsonOutputParser()
    result = await chain.ainvoke({
        "query": query,
        "metric_infos": yaml.dump(metric_infos, allow_unicode=True, sort_keys=False),
    })

    # 防御：result 应为指标名列表
    if not isinstance(result, list):
        logger.warning("filter_metric 返回结构异常：{}", type(result))
        return {"metric_infos": metric_infos}

    # 2. 按 LLM 结果过滤指标（浅拷贝遍历移除）
    for metric_info in metric_infos[:]:
        if metric_info["name"] not in result:
            metric_infos.remove(metric_info)

    logger.info("过滤后的指标信息：{}", [m["name"] for m in metric_infos])
    return {"metric_infos": metric_infos}
