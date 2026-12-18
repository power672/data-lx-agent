"""指标过滤节点（filter_metric）

两步过滤：
1. LLM 根据用户问题过滤候选指标，保留真正相关的指标；
2. 按当前身份角色过滤指标可见性（M1b-2 指标级），全被剔则改为反问。

注意：state 里的 MetricInfoState 只带 name，不带 id，
因此可见性查询以 metric_info.name 为键（实测该表 id 与 name 全表同值）。
"""

import yaml
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt

# 指标全部不可见时的反问文案（非错误，走 clarify 帧）
METRIC_CLARIFY_MESSAGE = "你的权限看不到这些指标，要看销售额吗？"


def _clarify_message(dropped: list[str]) -> str:
    """拼反问文案，把被剔的指标名写进去。

    dropped 为空（理论上不会走到全剔分支）时退回通用文案，
    不输出「你的权限看不到「」」这种空书名号。
    """
    if not dropped:
        return METRIC_CLARIFY_MESSAGE
    return f"你的权限看不到「{'、'.join(dropped)}」，要看销售额吗？"


def visible_to_role(visible_roles: str | None, role: str | None) -> bool:
    """判断某指标是否对角色可见。

    visible_roles 为逗号分隔的角色名；NULL 或空串表示全部角色可见。
    """
    if not visible_roles or not visible_roles.strip():
        return True
    if not role:
        return True
    return role.strip() in {r.strip() for r in visible_roles.split(",") if r.strip()}


async def filter_metric(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """过滤指标：先 LLM 相关度过滤，再角色可见性过滤。"""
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
        metric_infos = []
    else:
        # 2. 按 LLM 结果过滤指标（浅拷贝遍历移除）
        for metric_info in metric_infos[:]:
            if metric_info["name"] not in result:
                metric_infos.remove(metric_info)

    logger.info("LLM 过滤后的指标信息：{}", [m["name"] for m in metric_infos])

    # 3. 角色可见性过滤（M1b-2 指标级）
    identity = state.get("identity")

    # 明细类问句（「订单明细」「前 20 条」）本来就不需要任何指标，
    # LLM 把指标全剔是正常结果，不是"找不到相关内容"。
    # 若在此处反问，会把正常的明细查询拦下——2026-12-18 实测 C31 因此失败
    # （filter_metric 返回 [] → clarify → 不生成 SQL → "实际结果缺失"）。
    # 真正需要反问的是下面「角色可见性把指标全剔」那条分支，不受影响。
    if not metric_infos or identity is None:
        # 无身份即无权限语义可算，不剔也不报（鉴权失败早已在 resolve_scope 拦下）
        return {"metric_infos": metric_infos, "dropped_metrics": []}

    role = identity.get("role")
    meta_mysql_repository = runtime.context["meta_mysql_repository"]
    names = [m["name"] for m in metric_infos]
    role_map = await meta_mysql_repository.get_metric_visible_roles(names)

    dropped: list[str] = []
    for metric_info in metric_infos[:]:
        visible_roles = role_map.get(metric_info["name"])
        if not visible_to_role(visible_roles, role):
            dropped.append(metric_info["name"])
            metric_infos.remove(metric_info)

    if dropped:
        logger.info("按角色剔除不可见指标：role={} dropped={}", role, dropped)

    # 4. 全被剔 → 反问用户（clarify），不进入后续链路
    if not metric_infos:
        logger.info("指标全部不可见，转为反问：role={} names={}", role, names)
        return {
            "clarify": _clarify_message(dropped),
            "metric_infos": [],
            "dropped_metrics": dropped,
        }

    logger.info("过滤后的指标信息：{}", [m["name"] for m in metric_infos])
    # 部分剔除也写回 state，便于前端将来提示「已隐藏 N 个指标」
    return {"metric_infos": metric_infos, "dropped_metrics": dropped}
