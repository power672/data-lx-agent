"""指标级可见性单测（M1b-2，tasks 2.4）

覆盖：加盟商看 GMV+毛利率 → 只剩 GMV；全部不可见 → clarify 且 metric_infos 空；
总部 → 全部保留；route_after_filter_metric 的分支。

visible_roles 的取值格式与生产一致（逗号分隔六角色词表），
桩数据来源：meta.metric_info 实测（2026-12-12）。
"""

import asyncio

import pytest
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.runnables import RunnableLambda

from app.agent.graph import route_after_extra_context
from app.agent.nodes.filter_metric import (
    METRIC_CLARIFY_MESSAGE,
    filter_metric,
    visible_to_role,
)


class _FakeWriter:
    def __init__(self):
        self.events = []

    def __call__(self, obj):
        self.events.append(obj)


class _FakeRuntime:
    def __init__(self, context=None):
        self.stream_writer = _FakeWriter()
        self.context = context or {}


class _FakeLlm:
    """假 LLM：把候选指标名全部原样返回（相当于「全部相关」）。"""

    def __init__(self, names):
        self._names = names

    def __call__(self, prompt_value):
        return str(self._names)

    def __or__(self, other):
        return _FakeChain(self._names)


class _FakeChain:
    def __init__(self, names):
        self._names = names

    async def ainvoke(self, _inputs):
        return list(self._names)


class _FakePrompt:
    def __or__(self, other):
        return other

    def __call__(self, *args, **kwargs):
        return ""

    def invoke(self, *args, **kwargs):
        return ""

    async def ainvoke(self, *args, **kwargs):
        return ""


class _FakeMetaRepo:
    """假 meta 仓储：visible_roles 用真实格式（逗号分隔角色名）。"""

    def __init__(self, role_map):
        self._role_map = role_map
        self.calls = []

    async def get_metric_visible_roles(self, metric_names):
        self.calls.append(list(metric_names))
        return {n: self._role_map.get(n) for n in metric_names if n in self._role_map}


def _metric(name):
    return {
        "name": name,
        "description": f"{name} 指标",
        "relevant_columns": ["dws_store_day.gmv"],
        "alias": [name],
    }


def _run(monkeypatch, names, role_map, role, llm_names=None):
    """跑一次 filter_metric，返回 (返回值, 假 meta 仓储)。"""
    import app.agent.nodes.filter_metric as mod

    # LLM 链路：prompt | llm | JsonOutputParser() 全部短路为固定指标名列表
    fake_chain = _FakeChain(llm_names if llm_names is not None else names)
    monkeypatch.setattr(
        mod, "PromptTemplate", lambda **kwargs: _FakePrompt()
    )
    monkeypatch.setattr(mod, "JsonOutputParser", lambda: fake_chain)

    repo = _FakeMetaRepo(role_map)
    context = {"llm": _FakeLlm(names), "meta_mysql_repository": repo}
    state = {
        "query": "2026 年 11 月销售额和毛利率",
        "metric_infos": [_metric(n) for n in names],
        "identity": {"user_id": "u-x", "role": role, "org_paths": ["/HQ/"], "visible_cols": ["public", "cost"]},
    }
    result = asyncio.run(filter_metric(state, _FakeRuntime(context)))
    return result, repo


# 真实取值：GMV 六角色可见；毛利率类（sales_per_sqm）仅 hq/region/area
_ROLE_MAP = {
    "GMV": "hq,region,area,supervisor,store,franchisee",
    "sales_per_sqm": "hq,region,area",
}


def test_franchisee_keeps_only_visible_metric(monkeypatch):
    """加盟商请求 GMV + 毛利率 → 只剩 GMV；被剔名写回 dropped_metrics，不反问。"""
    result, repo = _run(monkeypatch, ["GMV", "sales_per_sqm"], _ROLE_MAP, "franchisee")

    assert [m["name"] for m in result["metric_infos"]] == ["GMV"]
    assert result["dropped_metrics"] == ["sales_per_sqm"]
    assert "clarify" not in result
    assert repo.calls == [["GMV", "sales_per_sqm"]]


def test_all_metrics_invisible_returns_clarify(monkeypatch):
    """加盟商请求的指标全部不可见 → clarify 带上被剔指标名 + metric_infos 为空。"""
    result, _ = _run(monkeypatch, ["sales_per_sqm"], _ROLE_MAP, "franchisee")

    assert result["metric_infos"] == []
    assert result["dropped_metrics"] == ["sales_per_sqm"]
    assert "sales_per_sqm" in result["clarify"]
    assert result["clarify"] == "你的权限看不到「sales_per_sqm」，要看销售额吗？"


def test_clarify_message_contains_dropped_metric_name(monkeypatch):
    """全剔时 clarify 文案必须点名被剔的真实指标，不能是占位/泛化文案。

    断言用 meta.metric_info 的真实指标名（sales_per_sqm，实测 visible_roles
    仅 hq/region/area）。本库无中文指标名，故不能断言中文名。
    """
    result, _ = _run(monkeypatch, ["sales_per_sqm"], _ROLE_MAP, "franchisee")

    clarify = result["clarify"]
    assert "sales_per_sqm" in clarify
    # 不能退回通用文案（通用文案不含任何指标名）
    assert clarify != METRIC_CLARIFY_MESSAGE
    assert "这些指标" not in clarify


def test_hq_keeps_all_metrics(monkeypatch):
    """总部 hq 对两个指标都可见 → 全部保留，无 clarify。"""
    result, _ = _run(monkeypatch, ["GMV", "sales_per_sqm"], _ROLE_MAP, "hq")

    assert [m["name"] for m in result["metric_infos"]] == ["GMV", "sales_per_sqm"]
    assert "clarify" not in result


def test_visible_roles_null_means_all_visible():
    """visible_roles 为 NULL/空串 → 全部角色可见（结合路由函数一并验）。"""
    assert visible_to_role(None, "franchisee") is True
    assert visible_to_role("", "franchisee") is True
    assert visible_to_role("hq,region", "franchisee") is False
    assert visible_to_role("hq,region", "hq") is True
    # 路由：有 clarify 直接结束，否则继续生成 SQL
    assert route_after_extra_context({"clarify": METRIC_CLARIFY_MESSAGE}) == "__end__"
    assert route_after_extra_context({"clarify": None}) == "generate_sql"
