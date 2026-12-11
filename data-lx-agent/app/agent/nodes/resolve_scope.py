"""辖域解析节点（resolve_scope，M1b-1）

把身份里的 `org_paths` 解析为门店 ID 集合，供 `inject_scope` 注入 SQL。
与 `resolve_org` 的区别：`resolve_org` 解析的是**业务范围**（问句里提到的组织），
本节点解析的是**权限辖域**（调用者被允许看的门店），两者互不替代。

不调用 LLM；解析失败即拒绝（铁律 P1），不降级放行。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger

# 缓存：key = (role, tuple(sorted(org_paths)))，value = store_id 列表（varchar，形如 S00001）
_scope_cache: dict[tuple[str, tuple[str, ...]], list[str]] = {}


def clear_scope_cache() -> None:
    """清空辖域缓存（测试与运维使用；org 树变更后需调用）。"""
    _scope_cache.clear()


async def resolve_scope(state: DataAgentState, runtime: Runtime[DataAgentContext]) -> dict:
    """把 identity.org_paths 解析为 store_ids，写入 state。

    返回 error 的三种情况：未鉴权 / 解析为空 / 查库异常。均不降级。
    """
    writer = runtime.stream_writer

    identity = state.get("identity")
    if identity is None:
        logger.warning("resolve_scope：identity 为空，拒绝查询")
        return {"fatal_error": "未经鉴权，不得查询", "rejected_reason": "scope_resolve_failed"}

    org_paths = identity["org_paths"]
    role = identity["role"]
    writer({"stage": "解析数据辖域"})

    cache_key = (role, tuple(sorted(org_paths)))
    cached = _scope_cache.get(cache_key)
    if cached is not None:
        logger.info("辖域缓存命中：role={} paths={} stores={}", role, org_paths, len(cached))
        return {"store_ids": list(cached), "scope_paths": list(org_paths)}

    dw_mysql_repository = runtime.context["dw_mysql_repository"]

    try:
        store_ids = await dw_mysql_repository.fetch_store_ids(org_paths)
    except Exception as e:  # noqa: BLE001
        logger.exception("辖域解析异常：role={} paths={}", role, org_paths)
        return {
            "fatal_error": f"辖域解析失败：{e}",
            "rejected_reason": "scope_resolve_failed",
        }

    if not store_ids:
        logger.warning("辖域解析为空：role={} paths={}", role, org_paths)
        return {"fatal_error": "辖域解析为空", "rejected_reason": "scope_resolve_failed"}

    _scope_cache[cache_key] = store_ids
    logger.info("辖域解析完成：role={} paths={} stores={}", role, org_paths, len(store_ids))
    writer({"stage": f"辖域解析完成（{len(store_ids)} 家门店）"})
    return {"store_ids": list(store_ids), "scope_paths": list(org_paths)}