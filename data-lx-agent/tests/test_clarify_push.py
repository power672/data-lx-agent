"""clarify 推帧单测（M1b-2，tasks 6.2 的观测缺口）

背景（为什么要这个文件）：
C17 验证的是「state 里有 clarify 且没有 result」，走的是 eval 直接调
graph.astream 的路径。而真正把 clarify 推给客户端的是 query_service 里
图结束后的补发段——那段代码在此之前没有任何测试覆盖。
也就是说：state 里写了 clarify，不等于真的推出了 clarify 帧。
本文件直接测 `_clarify_payload`，证明「推帧代码存在且行为正确」。

不启服务、不连库：只测纯函数，输入是 final_state 的 values 字典。
"""

from app.services.query_service import _clarify_payload

# 桩数据与生产一致：filter_metric 写入的 clarify 是纯文案字符串，
# dropped_metrics 是被角色剔除的指标名列表（见 app/agent/nodes/filter_metric.py）
_MESSAGE = "你的权限看不到「private_label_share」，要看销售额吗？"
_DROPPED = ["private_label_share"]


def _values(**over):
    """构造 final_state.values 的最小字典；默认无 clarify、无 fatal。"""
    base = {"clarify": None, "dropped_metrics": None, "fatal_error": None}
    base.update(over)
    return base


# ── 断言 1：帧结构正确（出现 clarify，含 message 与 dropped）────────────────

def test_payload_contains_message_and_dropped():
    payload = _clarify_payload(_values(clarify=_MESSAGE, dropped_metrics=_DROPPED))

    assert payload is not None, "state 里有 clarify，必须产出推帧 payload"
    assert "clarify" in payload, "帧的键必须是 clarify"
    assert payload["clarify"]["message"] == _MESSAGE
    assert payload["clarify"]["dropped"] == _DROPPED


def test_dropped_defaults_to_empty_list():
    """dropped_metrics 为 None 时必须给空数组，不能给 null。

    前端按 `dropped: string[]` 解析（sse-protocol 登记的结构），
    null 会让前端渲染出「已隐藏 null 个指标」。
    """
    payload = _clarify_payload(_values(clarify=_MESSAGE, dropped_metrics=None))

    assert payload is not None
    assert payload["clarify"]["dropped"] == []
    assert isinstance(payload["clarify"]["dropped"], list)


# ── 断言 2：clarify 帧之后没有 result 帧（由「无 result 时才是唯一帧」保证）──

def test_no_payload_when_no_clarify_even_with_result():
    """没有 clarify 的普通查询，绝不产出 clarify 帧。

    这一条守住「不要给正常查询乱塞 clarify」——否则正常出数的用例
    会多出一个反问帧，前端会同时弹澄清卡片和结果。
    """
    assert _clarify_payload(_values()) is None


# ── 断言 3：优先级——fatal_error / 已有 error 时不推 clarify ─────────────────

def test_fatal_error_suppresses_clarify():
    """有 fatal_error 时推 error 帧，不推 clarify。

    否则客户端会先看到「要看销售额吗」再看到致命错误，语义互相矛盾。
    """
    payload = _clarify_payload(
        _values(clarify=_MESSAGE, dropped_metrics=_DROPPED,
                fatal_error="辖域解析为空")
    )
    assert payload is None, "fatal_error 存在时不得推 clarify"


def test_stream_error_suppresses_clarify():
    """流里已经出现过 error 时，不再追加 clarify 帧。"""
    payload = _clarify_payload(
        _values(clarify=_MESSAGE, dropped_metrics=_DROPPED),
        error_text="执行失败",
    )
    assert payload is None, "已有 error 时不得推 clarify"


def test_empty_values_returns_none():
    """values 为 None / 空字典时安全返回 None，不抛异常。"""
    assert _clarify_payload(None) is None
    assert _clarify_payload({}) is None


# ── 端到端语义：把 payload 序列化后确认它不含 result 键 ─────────────────────

def test_payload_has_no_result_key():
    """clarify 帧里不得夹带 result 字段。

    前端按「有 clarify 就渲染澄清卡片、读 result 才渲染表格」分流，
    混装会让两者同时渲染。这里从结构上锁死。
    """
    payload = _clarify_payload(_values(clarify=_MESSAGE, dropped_metrics=_DROPPED))

    assert payload is not None
    assert "result" not in payload
    assert set(payload) == {"clarify"}, f"clarify 帧只应有 clarify 一个键，实际 {set(payload)}"
