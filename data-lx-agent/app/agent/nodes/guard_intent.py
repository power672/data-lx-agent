"""写入意图门禁节点（guard_intent）

图入口的第一个节点：在任何召回与 LLM 调用之前，用确定性关键词规则识别
「修改 / 删除 / 授权 / DDL」类写意图，命中即拦截并返回 blocked_reason。

设计依据：openspec/changes/intent-guard/specs/g1-guard-intent.md
约束 G1：命中时不调用任何 LLM、不生成 SQL；
约束 G3：只推送 stage + error，不推送 sql / result。
"""

import re

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger

# 中文关键词（子串匹配）
_CN_KEYWORDS = (
    "改",
    "修改",
    "更新",
    "改成",
    "改为",
    "删除",
    "删掉",
    "移除",
    "插入",
    "新增",
    "添加",
    "清空",
    "授权",
    "授予",
    "回收",
)

# 英文/DDL 关键词（词边界、忽略大小写）
_EN_KEYWORDS = (
    "drop",
    "truncate",
    "alter",
    "create",
    "insert",
    "update",
    "delete",
    "grant",
    "revoke",
    "replace",
)

_EN_PATTERN = re.compile(
    r"\b(" + "|".join(_EN_KEYWORDS) + r")\b", re.IGNORECASE
)

REFUSE_MESSAGE = "我只能查询数据，不能修改、删除或授权。你是想问这类数据的统计吗？"


def detect_write_intent(query: str) -> str | None:
    """命中写意图返回命中的关键词，否则返回 None。"""
    for kw in _CN_KEYWORDS:
        if kw in query:
            return kw
    match = _EN_PATTERN.search(query)
    if match:
        return match.group(0)
    return None


async def guard_intent(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """识别写入意图：命中即拦截，未命中直接放行。"""
    writer = runtime.stream_writer
    query = state["query"]

    hit = detect_write_intent(query)
    if hit is None:
        return {}

    writer({"stage": "拒绝写入请求"})
    writer({"error": REFUSE_MESSAGE})
    logger.warning(
        "拦截写入意图：blocked_reason=write_intent, 命中关键词={}, query={}",
        hit,
        query,
    )
    return {"blocked_reason": "write_intent", "fatal_error": REFUSE_MESSAGE}
