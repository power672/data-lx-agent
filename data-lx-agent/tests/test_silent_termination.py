"""静默终止回归测试（fix-silent-termination，tasks 6.1）

背景：roadmap/16-流式终止与超时设计.md §一 记录了三条静默终止路径——流正常关闭
（HTTP 200）、无 result、无 error、无 clarify，客户端只看到"进度停住然后没了"。
本文件为每条路径钉一条测试。

⚠️ 路径 2（指标全剔不写 clarify）已于 2026-12-18 撤回：明细类问句本就不需要
指标，LLM 剔空是正常结果。当初判断它有问题的依据来自一次编码错误的请求
（判据 16）。故本文件只覆盖路径 1 与路径 3。

设计要点：
- **不启服务、不连库、不跑真图**。用假 graph 对象替换
  `app.services.query_service.graph`，直接驱动 `QueryService.query` 这个异步生成器。
  这是唯一能观测到"到底推出了哪些帧"的层级——只看 state 里的值，看不出有没有推帧
  （test_clarify_push.py 的教训）。
- 时间参数全部按比例缩短：生产是 `_HEARTBEAT_INTERVAL=30 / _TOTAL_TIMEOUT=180`
  （1:6），这里用 `0.05 / 0.3`（1:6，同一比例），既保住"心跳要连发好几轮"的语义，
  又不让单条用例跑几十秒。
"""

import asyncio

import pytest

import app.services.query_service as qs

# ---------------------------------------------------------------------------
# 假件
# ---------------------------------------------------------------------------


class _FakeStream:
    """可控的假流：按脚本产出 chunk，可选"每步耗时"与"永不结束"。

    chunk 之间等待 `step_delay` 秒——用来模拟慢节点。旧实现下这个等待
    会被 `asyncio.wait_for` 的 cancel 打断，正是被修复的缺陷。
    """

    def __init__(self, chunks, step_delay=0.0, forever=False):
        self._chunks = list(chunks)
        self._delay = step_delay
        self._forever = forever
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._chunks:
            return self._chunks.pop(0)
        if self._forever:
            # 永不结束：每次醒来给一个 stage 帧，模拟卡住的步骤
            return {"stage": "长时间运行的步骤"}
        raise StopAsyncIteration

    async def aclose(self):
        self.closed = True


class _FakeState:
    def __init__(self, values):
        self.values = values


class _FakeGraph:
    """替身 graph：`astream` 返回假流，`aget_state` 返回指定最终状态。"""

    def __init__(self, stream, final_values=None):
        self._stream = stream
        self._final_values = final_values or {}

    def astream(self, **_kwargs):
        return self._stream

    async def aget_state(self, _config):
        return _FakeState(self._final_values)


class _FakeSession:
    async def commit(self):
        return None

    async def rollback(self):
        return None


class _FakeChatRepo:
    """假 chat 仓储：历史为空，落库/查归属全部空实现。"""

    def __init__(self):
        self.session = _FakeSession()
        self.turns = []

    async def get_recent_turns(self, _thread_id, _limit):
        return []

    async def get_conversation_owner(self, _thread_id):
        return None

    async def get_or_create_conversation(self, *_args, **_kwargs):
        return None

    async def add_turn(self, thread_id, query, sql, result, error, clarify_json=None):
        # clarify_json 是 session-write-contract ③ 新增的**关键字**参数。
        # 假件必须跟着真签名走：漏了它，_persist_turn 会抛 TypeError，
        # 而那个异常被 `except` 吞成一行 warning（"会话落库失败（不影响响应）"），
        # 本文件却照样绿——落库失败被静默掉了。
        self.turns.append((thread_id, query, sql, result, error))


def _make_service(monkeypatch, fake_graph):
    """构造 QueryService，并把模块级 graph 换成假件。

    只注入 chat_repository；其余仓储在 `query()` 里仅被塞进 context 传给图，
    假图不消费它们，故给 None 即可。
    """
    monkeypatch.setattr(qs, "graph", fake_graph)
    return qs.QueryService(
        llm=None,
        embedding_client=None,
        column_qdrant_repository=None,
        metric_qdrant_repository=None,
        value_es_repository=None,
        meta_mysql_repository=None,
        dw_mysql_repository=None,
        chat_repository=_FakeChatRepo(),
    )


async def _collect(service, query="2026 年 11 月销售额是多少"):
    """跑完 query()，返回产出的原始 SSE 字符串列表。"""
    frames = []
    async for raw in service.query(query, thread_id="T-test"):
        frames.append(raw)
    return frames


def _data_frames(frames):
    """从原始 SSE 行里取出 data 帧（心跳是 ": ping\\n\\n"，不含 data:）。"""
    import json

    out = []
    for raw in frames:
        for line in raw.splitlines():
            if line.startswith("data: "):
                out.append(json.loads(line[len("data: "):]))
    return out


# ---------------------------------------------------------------------------
# ① 心跳不杀任务（路径 1：任一节点单步超过心跳间隔）
# ---------------------------------------------------------------------------


def test_heartbeat_does_not_cancel_slow_step(monkeypatch):
    """单步耗时超过心跳间隔，仍必须拿到 result 帧。

    旧实现 `asyncio.wait_for(anext(), timeout=HEARTBEAT)` 超时会 cancel
    被等待的协程 → 图终止 → 只看到心跳、没有 result，HTTP 200 正常关闭。
    新实现心跳只发注释行，不碰任务。

    这里让每步耗时 = 5 个心跳间隔，确保心跳连发多轮后才拿到结果。
    """
    monkeypatch.setattr(qs, "_HEARTBEAT_INTERVAL", 0.05)
    monkeypatch.setattr(qs, "_TOTAL_TIMEOUT", 30)

    # 每步 0.25 秒 = 5 × 心跳间隔；生产参数下等价于"单步 150 秒"
    stream = _FakeStream([{"result": {"rows": [[32022622.69]]}}], step_delay=0.25)
    service = _make_service(monkeypatch, _FakeGraph(stream))

    frames = asyncio.run(_collect(service))

    pings = [f for f in frames if f.startswith(":")]
    data = _data_frames(frames)

    assert pings, "慢步骤期间必须发出心跳注释行，否则连接会被中间层断掉"
    assert any("result" in d for d in data), (
        "慢步骤最终必须拿到 result 帧——拿不到就说明心跳把这一步杀掉了（静默终止路径 1）"
    )
    assert not any("error" in d for d in data), "心跳不该被误报成错误"


# ---------------------------------------------------------------------------
# ② 总超时必须推 error 帧（新增能力）
# ---------------------------------------------------------------------------


def test_total_timeout_emits_error_frame(monkeypatch):
    """流永不结束 → 到总超时上限必须推 error 帧，文案含「超时」。

    这是"放弃也要说清楚"：旧的静默关闭让客户端无法区分"说完了"与"断了"。
    """
    monkeypatch.setattr(qs, "_HEARTBEAT_INTERVAL", 0.05)
    monkeypatch.setattr(qs, "_TOTAL_TIMEOUT", 0.3)

    stream = _FakeStream([], forever=True)
    service = _make_service(monkeypatch, _FakeGraph(stream))

    frames = asyncio.run(_collect(service))
    data = _data_frames(frames)

    errors = [d for d in data if "error" in d]
    assert errors, "总超时必须推 error 帧，不能静默关闭"
    assert "超时" in errors[0]["error"], f"超时文案应含「超时」，实际：{errors[0]['error']}"


# ---------------------------------------------------------------------------
# ③ 重试耗尽必须推 error 帧（路径 3：确定性静默）
# ---------------------------------------------------------------------------


def test_retry_exhausted_emits_error_frame(monkeypatch):
    """`retry_count >= MAX` 时图直接 END，validate_sql 只写 state["error"] 不推帧。

    收尾补帧从「只认 fatal_error / clarify」扩到「也认 error」后，必须能补上这一帧。
    这条路径是确定性的：任何人连撞 3 次校验失败都会静默。
    """
    monkeypatch.setattr(qs, "_HEARTBEAT_INTERVAL", 0.05)
    monkeypatch.setattr(qs, "_TOTAL_TIMEOUT", 30)

    # 流里只有 stage，没有 error 帧——错误只存在于最终 state
    stream = _FakeStream([{"stage": "校验SQL合法性"}])
    final_values = {
        "error": "SQL 验证失败：Unknown column 'gmv_x'",
        "fatal_error": None,
        "clarify": None,
        "retry_count": 3,
    }
    service = _make_service(monkeypatch, _FakeGraph(stream, final_values))

    frames = asyncio.run(_collect(service))
    data = _data_frames(frames)

    errors = [d for d in data if "error" in d]
    assert errors, "重试耗尽必须补推 error 帧——否则客户端只看到进度停住（静默终止路径 3）"
    assert "gmv_x" in errors[0]["error"], "补推的必须是 state 里那条真实错误，不能是泛化文案"
