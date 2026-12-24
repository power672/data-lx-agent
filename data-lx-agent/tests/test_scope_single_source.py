"""辖域单次来源（AccessPlan 摸底，例 3）

要钉的事：**辖域只能有一个算法、一份缓存、一个 TTL。**

背景（2026-12-24 摸底实测）：改之前 `resolve_scope` 查 `fetch_store_ids` 后写入
进程级 dict 缓存，而 `clear_scope_cache()` **全仓零调用者**——组织树变更后
缓存永不过期。同时 `resolve_org` 每次都**实时**再查一次 `fetch_store_ids`。
于是同一次查询里会出现两个「辖域」数字：一个来自可能过期的缓存，
一个来自实时库。

更有害的不是这两个数字不同，而是**它们本来就不是同一份数据**：
- `resolve_scope` 查 `identity.org_paths` → **权限辖域**（我能看哪些店）
- `resolve_org` 查问句命中组织 → **业务范围**（用户问的是哪些店）

所以修法不能是「两处都用同一个值」（那会让交集检查变成自己和自己比，
C15 的拒绝逻辑直接失效），而是：
1. 两处**共用同一份带 TTL 的缓存**（同一 prefix 在 TTL 内只查一次库）；
2. 缓存**有 TTL**，不再永不过期。

本文件 2 条测试分别钉住这两点。
"""

import asyncio

import pytest

from app.agent.nodes import resolve_scope as rs
from app.agent.nodes.resolve_org import resolve_org


class _BoomRepo:
    """`fetch_store_ids` 被直接调用就记一笔（不抛异常）。

    ⚠️ 原先设计成「抛 AssertionError」是**错的**，实测反证时发现：
    `resolve_org` 里有 `except Exception` 兜住查库失败（只记 warning 并跳过交集检查），
    AssertionError 属于 Exception 子类，会被它静默吞掉，测试照样 PASS。
    **只见过绿灯的检查不可信**——这里改成计数器，用「有没有被调用」判定。
    """

    def __init__(self):
        self.direct_calls = 0

    async def execute_sql(self, _sql):
        return [{"org_id": "R03-P07-长沙", "org_name": "长沙", "org_type": "city",
                 "level": 4, "path": "/HQ/R03/R03-P07/R03-P07-长沙/"}]

    async def fetch_store_ids(self, _org_paths):
        self.direct_calls += 1
        raise RuntimeError("若被直接调用，这里会抛；但测试只认 direct_calls")


class _CountingRepo:
    """记录调用次数与入参，返回固定集合。"""

    def __init__(self):
        self.calls: list[list[str]] = []

    async def execute_sql(self, _sql):
        return []

    async def fetch_store_ids(self, org_paths):
        self.calls.append(list(org_paths))
        # 每次返回不同的集合，便于断言「确实重新查了」而不是拿到旧值
        return [f"S{len(self.calls):03d}"]


class _Writer:
    def __init__(self):
        self.events = []

    def __call__(self, obj):
        self.events.append(obj)


class _Runtime:
    def __init__(self, repo):
        self.context = {"dw_mysql_repository": repo}
        self.stream_writer = _Writer()


# ── ④ resolve_org 走缓存入口，不直接调 repo.fetch_store_ids ──────────────


def test_resolve_org_uses_cached_entry_not_repo_directly():
    """④ `resolve_org` 不再直接调 `repo.fetch_store_ids`（证明它走同一入口）。

    做法：先预热缓存，再给一个「被直接调用就计数」的假仓储。
    若 resolve_org 仍直接调它 → `direct_calls == 1` → FAIL；
    走 `fetch_store_ids_cached` 则命中缓存，连 repo 都不碰 → `direct_calls == 0`。

    ⚠️ 为什么不用「抛异常」来证明：`resolve_org` 的 `except Exception` 会吞掉
    任何异常并跳过交集检查，抛异常的写法会让测试**假通过**（实测过）。
    计数不受异常处理影响。

    ⚠️ 这不是「resolve_org 不该查业务范围」——它必须查，否则 C15 失效。
    钉的是「**不直接**调 repo 的方法」，从而保证它和 resolve_scope
    共享同一份缓存与 TTL。
    """
    # 先预热缓存：让 cached 入口有值可命中，从而完全绕开 repo
    rs._scope_cache[("/HQ/R03/R03-P07/R03-P07-长沙/",)] = (
        ["S00062", "S00063"], rs.time.monotonic()
    )

    repo = _BoomRepo()
    runtime = _Runtime(repo)
    state = {"query": "长沙 2026 年 11 月销售额多少", "store_ids": ["S00062"], "identity": None}

    result = asyncio.run(resolve_org(state, runtime))

    assert repo.direct_calls == 0, (
        f"resolve_org 不应直接调 repo.fetch_store_ids（走了 {repo.direct_calls} 次），"
        "否则它和 resolve_scope 用的是两份数据、两个时点"
    )
    assert "fatal_error" not in result, f"不应被拒：{result}"
    assert result["org_scope"]["org_name"] == "长沙"


# ── ⑤ 缓存超过 TTL 后重新查询 ────────────────────────────────────────────


def test_scope_cache_refetches_after_ttl(monkeypatch):
    """⑤ 缓存超过 `SCOPE_CACHE_TTL` 后会重新查库（TTL 真的生效）。

    用 monkeypatch 伪造 `time.monotonic`，不真等 60 秒——
    真等会让测试慢到没人愿意跑，而「没人跑」本身就是最差的覆盖。

    断言的推进顺序：
      第一次查 → 查库 1 次
      TTL 内再查 → 仍是 1 次（命中缓存）
      越过 TTL 再查 → 变 2 次（重新查库）
    """
    repo = _CountingRepo()
    now = {"t": 1000.0}
    monkeypatch.setattr(rs.time, "monotonic", lambda: now["t"])

    async def run_once():
        return await rs.fetch_store_ids_cached(repo, ["/HQ/R01/"])

    path = ["/HQ/R01/"]

    asyncio.run(run_once())
    assert len(repo.calls) == 1, f"首次必须查库，实际 {len(repo.calls)} 次"

    # TTL 内（推进 59 秒，< 60）
    now["t"] += 59.0
    asyncio.run(run_once())
    assert len(repo.calls) == 1, "TTL 内应命中缓存，不该再查库"

    # 越过 TTL（再推进 2 秒，总计 61 > 60）
    now["t"] += 2.0
    asyncio.run(run_once())
    assert len(repo.calls) == 2, "超过 TTL 必须重新查库，否则组织树变更永不生效"

    # 确认 TTL 是常量而非魔法数散落在代码里
    assert rs.SCOPE_CACHE_TTL == 60.0
