"""组织范围解析节点（resolve_org）

把问句里的组织名（大区 / 省区 / 城市）解析为 `dim_org.path` 前缀，
供 `generate_sql` 生成 `o.path LIKE '<prefix>%'` 的谓词（约束 C5）。

不调用 LLM；未识别时不写 state（行为与变更前完全一致）。

结构：`detect_org` 为纯函数（不碰 IO），`resolve_org` 为图节点。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState, OrgScopeState
from app.core.log import logger

ORG_QUERY = "SELECT org_id, org_name, org_type, level, path FROM dim_org WHERE level BETWEEN 2 AND 4"


def detect_org(query: str, orgs: list[dict]) -> OrgScopeState | None:
    """按组织名匹配问句：名称长度降序，同长度取 level 最小者。"""
    candidates = sorted(orgs, key=lambda o: (-len(o["org_name"] or ""), o["level"]))
    for org in candidates:
        name = org["org_name"]
        if name and name in query:
            return {
                "org_id": org["org_id"],
                "org_name": name,
                "org_type": org["org_type"],
                "level": org["level"],
                "path_prefix": org["path"],
                "matched_by": "org",
            }
    return None


async def resolve_org(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """识别问句中的组织范围，写入 org_scope。"""
    writer = runtime.stream_writer
    writer({"stage": "识别组织范围"})

    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    orgs = await dw_mysql_repository.execute_sql(ORG_QUERY)

    hit = detect_org(state["query"], orgs)
    if not hit:
        logger.info("未识别组织范围：query={}", state["query"])
        writer({"stage": "未识别组织范围"})
        return {}

    logger.info(
        "识别组织范围：{}（{}，level {}，prefix {}）",
        hit["org_name"],
        hit["org_type"],
        hit["level"],
        hit["path_prefix"],
    )
    return {"org_scope": hit}
