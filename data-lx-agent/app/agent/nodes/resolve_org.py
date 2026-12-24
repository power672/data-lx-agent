"""组织范围解析节点（resolve_org）

把问句里的组织名（大区 / 省区 / 城市）解析为 `dim_org.path` 前缀，
供 `generate_sql` 生成 `o.path LIKE '<prefix>%'` 的谓词（约束 C5）。

不调用 LLM；未识别时不写 state（行为与变更前完全一致）。

M1b-1 起额外做一次**辖域交集检查**：若问句点名的组织所辖门店与调用者辖域
完全不相交，说明用户问的是自己看不到的区域，显式拒绝（不再返回 NULL 让用户困惑）。
只判「完全不相交」；部分重叠照常执行，由 inject_scope 自然限域。

结构：`detect_org` / `check_scope_overlap` 为纯函数（不碰 IO），`resolve_org` 为图节点。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.nodes.resolve_scope import fetch_store_ids_cached
from app.agent.state import DataAgentState, OrgScopeState
from app.core.log import logger

ORG_QUERY = "SELECT org_id, org_name, org_type, level, path FROM dim_org WHERE level BETWEEN 2 AND 4"

SCOPE_DENY_MESSAGE = "问询范围超出你的权限，请缩小到你可见的区域"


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


def check_scope_overlap(
    biz_store_ids: list[str] | None, store_ids: list[str] | None
) -> bool:
    """问询组织所辖门店与调用者辖域是否有交集。

    返回 True 表示可以继续（有交集，或无法判定）；
    返回 False 仅限「双方都能解析出门店且完全不相交」这一种情形。
    """
    if not biz_store_ids or not store_ids:
        return True
    return bool(set(biz_store_ids) & set(store_ids))


async def resolve_org(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """识别问句中的组织范围，写入 org_scope，并做辖域交集检查。"""
    writer = runtime.stream_writer
    writer({"stage": "识别组织范围"})

    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    orgs = await dw_mysql_repository.execute_sql(ORG_QUERY)

    hit = detect_org(state["query"], orgs)
    if not hit:
        logger.info("未识别组织范围：query={}", state["query"])
        writer({"stage": "未识别组织范围"})
        return {}

    # 辖域交集检查：只拒绝「完全不相交」，部分重叠交回 inject_scope 限域
    store_ids = state.get("store_ids")
    if store_ids:
        try:
            # 注意这里查的是「问句命中组织所辖的门店」（业务范围），
            # 与 state["store_ids"]（调用者的权限辖域）**是两份不同的数据**，
            # 不能互相替代——否则 check_scope_overlap 变成自己和自己比、恒 True，
            # C15（franchisee 问长沙）就不再被拒了。
            #
            # 走 resolve_scope 同一份缓存（fetch_store_ids_cached）：
            # 两个 prefix 不同仍会各查一次库（本来就该如此），但同一 prefix
            # 在 TTL 内复用结果，消除「同一次查询里两次拿到不同辖域」的窗口。
            biz_store_ids = await fetch_store_ids_cached(
                dw_mysql_repository, [hit["path_prefix"]]
            )
        except Exception as e:  # noqa: BLE001
            # 解析失败维持原有行为：不额外报错，让后续注入负责限域
            logger.warning(
                "问询组织门店解析失败，跳过交集检查：org={} err={}", hit["org_name"], e
            )
        else:
            if not check_scope_overlap(biz_store_ids, store_ids):
                logger.warning(
                    "问询范围超出辖域：query={} org={} biz_stores={} my_stores={}",
                    state["query"],
                    hit["org_name"],
                    len(biz_store_ids),
                    len(store_ids),
                )
                writer({"stage": "拒绝越权问询"})
                writer({"error": SCOPE_DENY_MESSAGE})
                return {
                    "fatal_error": SCOPE_DENY_MESSAGE,
                    "rejected_reason": "scope_disjoint",
                }

    logger.info(
        "识别组织范围：{}（{}，level {}，prefix {}）",
        hit["org_name"],
        hit["org_type"],
        hit["level"],
        hit["path_prefix"],
    )
    return {"org_scope": hit}
