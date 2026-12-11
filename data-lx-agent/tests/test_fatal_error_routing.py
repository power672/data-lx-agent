"""致命错误路由单测（M1b-1）

阳性对照：必须证明 fatal_error 会让图立即终止，且下游节点不会清除它。
若本文件的 4 条全绿而全量评测仍 13/13，说明修复无效。
"""

import asyncio

import pytest

from app.agent.graph import route_on_fatal
from app.agent.nodes.inject_scope import inject_scope
from app.agent.nodes.resolve_org import (
    SCOPE_DENY_MESSAGE,
    check_scope_overlap,
    resolve_org,
)
from app.agent.nodes.validate_sql import validate_sql


class _FakeWriter:
    def __init__(self):
        self.events = []

    def __call__(self, obj):
        self.events.append(obj)


class _FakeRuntime:
    def __init__(self, context=None):
        self.stream_writer = _FakeWriter()
        self.context = context or {}


def test_route_on_fatal_returns_end_when_fatal_set():
    """有 fatal_error → 路由到 end。"""
    assert route_on_fatal({"fatal_error": "未经鉴权，不得查询"}) == "end"


def test_route_on_fatal_returns_next_when_clean():
    """无 fatal_error → 路由到 next。"""
    assert route_on_fatal({"fatal_error": None}) == "next"
    assert route_on_fatal({}) == "next"


def test_validate_sql_does_not_clear_fatal_error():
    """validate_sql 的返回值不含 fatal_error 键 —— 它不碰这个字段。

    这是关键阳性对照：旧实现里 validate_sql 返回 {"error": None}，
    会把上游写入的 error 覆盖掉；fatal_error 独立成字段后不可被覆盖。
    """
    runtime = _FakeRuntime()
    state = {
        "sql": "SELECT SUM(gmv) AS t FROM dws_store_day",
        "fatal_error": "未经鉴权，不得查询",
        "error": None,
        "blocked_reason": None,
        "query": "今年销售额",
    }
    # 用假 repository 避免连库：validate_sql 只是 EXPLAIN
    class _Repo:
        async def validate_sql(self, sql):
            return None

    runtime.context = {"dw_mysql_repository": _Repo()}

    result = asyncio.run(validate_sql(state, runtime))

    assert "fatal_error" not in result, "validate_sql 不得写 fatal_error（否则会覆盖上游的拒绝原因）"


def test_inject_scope_failure_sets_fatal_error():
    """store_ids 为空 → 返回 fatal_error，且不含 "error" 键。"""
    runtime = _FakeRuntime()
    state = {"sql": "SELECT 1", "store_ids": [], "scope_paths": [], "last_injected_hash": None}

    result = asyncio.run(inject_scope(state, runtime))

    assert result.get("fatal_error") == "未解析辖域，拒绝生成"
    assert "error" not in result


# ---- resolve_org 辖域交集检查（M1b-1） ----

_CS_ORG = {
    "org_id": "R03-P07-长沙",
    "org_name": "长沙",
    "org_type": "city",
    "level": 4,
    "path": "/HQ/R03/R03-P07/R03-P07-长沙/",
}


class _OrgRepo:
    """假仓储：execute_sql 固定返回组织表，fetch_store_ids 固定返回问询组织的门店。"""

    def __init__(self, biz_store_ids, fetch_raises=False):
        self._biz_store_ids = biz_store_ids
        self._fetch_raises = fetch_raises
        self.fetch_calls = 0

    async def execute_sql(self, sql):
        return [_CS_ORG]

    async def fetch_store_ids(self, org_paths):
        self.fetch_calls += 1
        if self._fetch_raises:
            raise RuntimeError("dim_org 查询失败")
        return list(self._biz_store_ids)


def _run_resolve_org(my_store_ids, biz_store_ids, fetch_raises=False):
    repo = _OrgRepo(biz_store_ids, fetch_raises)
    runtime = _FakeRuntime(context={"dw_mysql_repository": repo})
    state = {"query": "长沙 2026 年 11 月销售额多少", "store_ids": my_store_ids}
    result = asyncio.run(resolve_org(state, runtime))
    return result, runtime, repo


def test_org_scope_disjoint_sets_fatal_error():
    """问询组织门店 {A,B} 与辖域 {C,D} 无交集 → 返回 fatal_error，且不写 org_scope。"""
    result, runtime, repo = _run_resolve_org(
        my_store_ids=["S00044", "S00045"],
        biz_store_ids=["S00062", "S00063"],
    )

    assert result.get("fatal_error") == SCOPE_DENY_MESSAGE
    assert "org_scope" not in result, "已拒绝时不应继续写业务范围"
    assert repo.fetch_calls == 1
    # 拒绝原因必须推给客户端，否则前端只看到空结果
    assert {"error": SCOPE_DENY_MESSAGE} in runtime.stream_writer.events


def test_org_scope_overlapping_passes():
    """问询组织门店 {A,B} 与辖域 {B,C} 有交集 → 不拒绝，正常写 org_scope。"""
    result, _, _ = _run_resolve_org(
        my_store_ids=["S00044", "S00045"],
        biz_store_ids=["S00045", "S00062"],
    )

    assert "fatal_error" not in result
    assert result["org_scope"]["org_name"] == "长沙"