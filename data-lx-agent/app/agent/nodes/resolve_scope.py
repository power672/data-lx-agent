"""辖域解析节点（resolve_scope，M1b-1）

把身份里的 `org_paths` 解析为门店 ID 集合，供 `inject_scope` 注入 SQL。
与 `resolve_org` 的区别：`resolve_org` 解析的是**业务范围**（问句里提到的组织），
本节点解析的是**权限辖域**（调用者被允许看的门店），两者互不替代。

不调用 LLM；解析失败即拒绝（铁律 P1），不降级放行。
"""

import time

from langgraph.runtime import Runtime

from app.agent.access_plan import AccessPlan
from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger

# 辖域缓存 TTL（秒）。
#
# 为什么需要 TTL（2026-12-24，修例 3）：
# 原实现是进程级 dict，`clear_scope_cache()` 只有定义、**全仓零调用者**——
# 于是组织树变更（新开门店、门店换组织）后，缓存永不过期，
# 「新开的店最长无限期不会被注入辖域」。
#
# 为什么是 60 秒而不是别的：
# ① 它是**正确性**的兜底，不是性能优化。查一次 100 家店的
#    `dim_org JOIN dim_store` 实测 < 5ms，全表也就百来行；
#    真要性能，正确答案是去掉缓存而不是调大 TTL。
# ② 60s 的量级依据：`dim_org` / `dim_store` 是**维度表**，不是事实表。
#    本项目里它的变更方式是「跑一次迁移脚本」（见 app/scripts/migrate_*.py），
#    没有在线实时写入路径。一次迁移跑完到被人察觉，量级是分钟不是秒。
# ③ 选 60s 而不是 0（不缓存）：每次请求 3 次查库（resolve_scope 1 次 +
#    resolve_org 每个问句 1 次）在同一进程里会变成常态；而评测一轮 41 条
#    用例 = 82 次重复查询，纯属浪费。
# ④ 选 60s 而不是 600s：TTL 越长，迁移后不一致窗口越长。60s 是最坏情况下
#    一个人「改完立刻验证」也要等一分钟——比这更短没有意义（他自己都在看日志），
#    比这更长则会让一次错误缓存跨过一次人工验证。
#
# ⚠️ TTL 只解决「缓存永不过期」。**同一进程内两个 prefix 的查询仍是两次**，
# 因为它们本来就该是两次（一个查权限辖域、一个查问句业务范围，是不同数据）。
SCOPE_CACHE_TTL = 60.0

# 缓存：key = (tuple(sorted(org_paths)),)，value = (store_id 列表, 写入时刻)
# 不含 role：store_ids 只由 path 决定，role 不进 SQL（原实现把 role 放进 key，
# 导致同一组 path 按不同 role 各存一份，纯属浪费；role 只用于日志）。
_scope_cache: dict[tuple[str, ...], tuple[list[str], float]] = {}


def clear_scope_cache() -> None:
    """清空辖域缓存（测试与运维使用；org 树变更后需调用）。

    ⚠️ TTL 是兜底，不是替代：迁移脚本跑完后**应当**显式调它，
    否则最长 60s 内仍会用旧数据。生产侧目前没有调用点（见 roadmap/11 待升级项）。
    """
    _scope_cache.clear()


async def fetch_store_ids_cached(dw_mysql_repository, org_paths: list[str]) -> list[str]:
    """按路径前缀取门店集合，带 TTL 缓存。

    `resolve_scope`（权限辖域）与 `resolve_org`（问句业务范围）**共用这一个入口**，
    这样同一 prefix 在同一 TTL 窗口内只会拿到同一份结果，
    消除「同一次查询里两次 fetch_store_ids 得到不同辖域」的窗口。

    不能因为「两处都调它」就把两处的语义混成一个：传进来的 org_paths 是
    **不同来源**（一个来自 identity、一个来自问句命中组织），返回的是两份
    不同的门店集合。共用缓存 ≠ 共用答案。
    """
    key = tuple(sorted(org_paths))
    now = time.monotonic()
    hit = _scope_cache.get(key)
    if hit is not None:
        store_ids, stamp = hit
        if now - stamp < SCOPE_CACHE_TTL:
            logger.info(
                "辖域缓存命中：paths={} stores={} age={:.1f}s",
                org_paths,
                len(store_ids),
                now - stamp,
            )
            return list(store_ids)
        # 过期：删掉再查，避免下面写入时留下旧条目（dict 赋值会覆盖，删除只是显式化）
        _scope_cache.pop(key, None)

    store_ids = await dw_mysql_repository.fetch_store_ids(org_paths)
    _scope_cache[key] = (list(store_ids), now)
    return list(store_ids)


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

    dw_mysql_repository = runtime.context["dw_mysql_repository"]

    try:
        store_ids = await fetch_store_ids_cached(dw_mysql_repository, org_paths)
    except Exception as e:  # noqa: BLE001
        logger.exception("辖域解析异常：role={} paths={}", role, org_paths)
        return {
            "fatal_error": f"辖域解析失败：{e}",
            "rejected_reason": "scope_resolve_failed",
        }

    if not store_ids:
        logger.warning("辖域解析为空：role={} paths={}", role, org_paths)
        return {"fatal_error": "辖域解析为空", "rejected_reason": "scope_resolve_failed"}

    logger.info("辖域解析完成：role={} paths={} stores={}", role, org_paths, len(store_ids))
    writer({"stage": f"辖域解析完成（{len(store_ids)} 家门店）"})
    return {
        "store_ids": list(store_ids),
        "scope_paths": list(org_paths),
        # 列级判决在此产出（第 6 项 ③）：本节点是图上最早同时具备
        # 「行（store_ids）」与「列（identity.visible_cols）」输入的位置。
        # identity 全程不可变（唯一写入点 query_service._build_state），
        # 故后续节点读本对象与「各自从 identity 现算」完全等价。
        #
        # ⚠️ 失败分支（identity is None / 辖域为空 / 查库异常）**不产出**本字段：
        # None 让「未经过 resolve_scope」与「判定为无权限」可区分——
        # 后者是 fatal_error 明确拒绝，不是静默放行（P1 铁律）。
        "access_plan": AccessPlan.from_identity(identity),
    }