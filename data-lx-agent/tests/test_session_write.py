"""会话写入契约测试（session-write-contract）

拦的是三处已经存在的缺口，同一个函数 `_persist_turn` 上：

  ① 写入契约未实现 —— 基线 `conversation-storage/spec.md` 写的是
     「客户端断开且既无 sql 也无 error 时不写」，实现是无条件写。
  ② 客户端断连不落库不审计 —— `GeneratorExit` 继承 `BaseException`，
     `except Exception` 抓不到，于是断开时成功/异常两分支都不进，直接落 finally。
  ③ clarify 帧不落库 —— `chat_turn` 只有 query/sql/result/error 四列，
     反问那轮除 query 外全 NULL，刷新后只剩进度条。

设计要点（为什么这么测）：
- **不启服务、不连库、不跑真图**。假 graph + 假 chat 仓储，直接驱动
  `QueryService.query` 这个异步生成器。这是唯一能观测到「到底写了什么」
  的层级：只看 `_persist_turn` 的参数，看不出断开那一刻它被怎么调用的。
- **不断言日志、只断言仓储收到的内容**。审计是结构化日志（`[AUDIT]` 前缀），
  用 monkeypatch 拦 `app.services.query_service.audit` 拿结构化的 kwargs，
  比去 grep 日志文本可靠：文本一改格式断言就假红。
- ③ 与 ④ 必须成对：只测「不写」无法证明「该写的时候还在写」，
  把条件写死成 `return False` 也能让 ③ 通过。
- ⑥ 是反证：把「不写」这一条去掉（`_should_persist_turn` 恒真），
  ③ 必须变红。这一步在本文件里用 monkeypatch 完成，不是靠人去改源码——
  否则这个测试自己也不知道自己有没有用。
"""

import asyncio
import json
from pathlib import Path

import pytest

import app.services.query_service as qs


# ---------------------------------------------------------------------------
# 假件（与 tests/test_silent_termination.py 同构，故意重复而不共享：
# 两个文件测的是不同契约，共用一个 fixture 目录会让「改坏一处、两个文件一起红」，
# 分不清是契约破了还是夹具漂了）
# ---------------------------------------------------------------------------


class _FakeStream:
    """可控的假流：按脚本产出 chunk；`forever=True` 时永不结束。"""

    def __init__(self, chunks=None, step_delay=0.0, forever=False):
        self._chunks = list(chunks or [])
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
            return {"stage": "长时间运行的步骤"}
        raise StopAsyncIteration

    async def aclose(self):
        self.closed = True


class _FakeState:
    def __init__(self, values):
        self.values = values


class _FakeGraph:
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
    """假 chat 仓储：把 add_turn 收到的每一轮原样记下来，供断言。"""

    def __init__(self):
        self.session = _FakeSession()
        self.turns: list[dict] = []

    async def get_recent_turns(self, _thread_id, _limit):
        return []

    async def get_conversation_owner(self, _thread_id):
        return None

    async def get_or_create_conversation(self, *_args, **_kwargs):
        return None

    async def add_turn(self, thread_id, query, sql, result, error, clarify_json=None):
        self.turns.append(
            {
                "thread_id": thread_id,
                "query": query,
                "sql": sql,
                "result": result,
                "error": error,
                "clarify_json": clarify_json,
            }
        )


@pytest.fixture()
def audit_spy(monkeypatch):
    """拦住 `_audit_turn` 里的 audit 调用，收集结构化 kwargs。

    审计是 `[AUDIT]` 前缀的 JSON 日志行，直接读日志文本会让断言依赖
    日志格式（改个字段顺序就假红）。拦函数拿 kwargs，测的是"审计被调用且
    参数对"，与格式无关。
    """
    records: list[dict] = []

    def _spy(**kwargs):
        records.append(kwargs)

    monkeypatch.setattr(qs, "audit", _spy)
    return records


def _make_service(monkeypatch, fake_graph):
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


def _run(service, query="2026 年 11 月销售额是多少"):
    """跑完 query()，返回原始 SSE 行列表。"""
    frames = []

    async def _collect():
        async for raw in service.query(query, thread_id="T-test"):
            frames.append(raw)

    asyncio.run(_collect())
    return frames


def _run_abort_after(service, take=1, query="2026 年 11 月销售额是多少"):
    """先取满 `take` 帧（让生成器停在某个 yield 上），再 `aclose()`——模拟客户端断开。

    ⚠️ **必须先取帧，不能让生成器停在「未启动」状态**。
    未启动的生成器调用 `aclose()` 只是把它标记为已关闭，**不会在挂起点注入
    GeneratorExit**，于是查询体一行都不执行——既不落库也不审计，
    看上去正好符合「断开不写」，实际是通过了一个没跑过的测试。
    （本文件第一版就是这么写的，被反证 ⑥ 当场抓住。）

    用 `gen.aclose()` 而不是 `gen.athrow(GeneratorExit())`：aclose 是 ASGI
    服务器在客户端断开时真正做的事，它会在挂起点抛 GeneratorExit。
    手动 athrow 绕过挂起点语义，测出来的东西不代表线上。

    取帧的边界由调用方决定：
      take=1 且首帧是 stage → 本轮尚无 sql（对应断言 ③ / ⑤）
      take=1 且首帧是 sql   → 本轮已出数（对应断言 ④）
    """

    async def _scenario():
        gen = service.query(query, thread_id="T-test")
        got = []
        try:
            for _ in range(take):
                got.append(await gen.__anext__())
        except StopAsyncIteration:
            pytest.fail(f"流在 {len(got)} 帧后就结束了，取不满 {take} 帧，无法模拟断开")
        finally:
            await gen.aclose()
        return got

    return asyncio.run(_scenario())


# ---------------------------------------------------------------------------
# ① 正常轮次（有 sql）→ 写 chat_turn，outcome=ok
# ---------------------------------------------------------------------------


def test_normal_turn_with_sql_is_persisted(monkeypatch, audit_spy):
    """有 sql 的正常轮次必须落库，审计 outcome=ok。

    这一条是"别把条件写过头"的底线：加了写入条件之后，正常轮次不能反而丢了。
    """
    stream = _FakeStream([{"sql": "SELECT SUM(gmv) FROM dw_sales"}, {"result": [{"gmv": 1}]}])
    service = _make_service(monkeypatch, _FakeGraph(stream, {"clarify": None}))

    _run(service)

    assert len(service.chat_repository.turns) == 1, "正常轮次必须写且只写一条"
    turn = service.chat_repository.turns[0]
    assert turn["sql"] == "SELECT SUM(gmv) FROM dw_sales"
    assert turn["query"] == "2026 年 11 月销售额是多少"
    assert turn["clarify_json"] is None, "非反问轮 clarify_json 必须是 NULL，不能写空对象"

    assert len(audit_spy) == 1
    assert audit_spy[0]["outcome"] == "ok", (
        f"有 result 的正常轮次 outcome 应为 ok，实际 {audit_spy[0]['outcome']}"
    )
    assert audit_spy[0]["rejected_reason"] is None


# ---------------------------------------------------------------------------
# ② clarify 轮次 → 写且 clarify_json 非空
# ---------------------------------------------------------------------------


def test_clarify_turn_persists_payload(monkeypatch, audit_spy):
    """反问轮次必须落库，且 clarify_json 是完整的 {message, dropped}。

    缺口 ③ 的原样复现：这一轮没有 sql、没有 result、没有 error，
    修复前它在表里除 query 外全是 NULL，刷新后前端只剩进度条。
    """
    message = "你的权限看不到「private_label_share」，要看销售额吗？"
    dropped = ["private_label_share"]
    stream = _FakeStream([{"stage": "筛选指标"}])
    service = _make_service(
        monkeypatch,
        _FakeGraph(stream, {"clarify": message, "dropped_metrics": dropped}),
    )

    frames = _run(service)

    # 先确认帧真的推出去了（否则下面测的是"没反问也落库"）
    data = [json.loads(l[len("data: "):]) for raw in frames for l in raw.splitlines()
            if l.startswith("data: ")]
    assert any("clarify" in d for d in data), "反问帧必须推给客户端"

    assert len(service.chat_repository.turns) == 1, "反问轮次必须落库"
    turn = service.chat_repository.turns[0]
    assert turn["sql"] is None and turn["result"] is None and turn["error"] is None
    assert turn["clarify_json"] is not None, "clarify_json 不能是 NULL——这正是缺口 ③"

    payload = json.loads(turn["clarify_json"])
    assert payload == {"message": message, "dropped": dropped}, (
        f"clarify_json 必须与 SSE clarify 帧载荷逐字一致，实际 {payload}"
    )

    assert len(audit_spy) == 1
    assert audit_spy[0]["outcome"] == "clarify"


# ---------------------------------------------------------------------------
# ③ 客户端断开 + 无 sql 无 error → 不写   ←→   ④ 客户端断开 + 已产出 sql → 写
# 这两条**必须成对**：只测 ③ 无法证明"该写的时候还在写"，
# 把条件写死成 return False 也能让 ③ 通过。
# ---------------------------------------------------------------------------


def test_disconnect_without_output_writes_nothing(monkeypatch, audit_spy):
    """客户端在什么都没产出时断开 → 不写 chat_turn（基线「空轮次不写」）。

    修复前这里会留下一条 query + 三个 NULL 的空记录。
    """
    # step_delay 让第一帧之前就有挂起点，aclose 才能注入 GeneratorExit
    stream = _FakeStream([{"stage": "检索字段"}], step_delay=0.01)
    service = _make_service(monkeypatch, _FakeGraph(stream, {"clarify": None}))

    _run_abort_after(service, take=1)  # 一帧都不取，直接关

    assert service.chat_repository.turns == [], (
        f"断开且无 sql/error/clarify 时不得落库，实际写了 {service.chat_repository.turns}"
    )


def test_disconnect_after_sql_still_persists(monkeypatch, audit_spy):
    """客户端在已经产出 sql 之后断开 → 仍要写（这一轮是有效的）。

    与上一条成对。缺了这一条，把 `_should_persist_turn` 写成恒 False
    也能让上一条通过——那等于"断了就不记"，用户投诉查询没记录时会无从查证。
    """
    stream = _FakeStream(
        [{"sql": "SELECT SUM(gmv) FROM dw_sales"}, {"stage": "执行 SQL"}],
        step_delay=0.01,
    )
    service = _make_service(monkeypatch, _FakeGraph(stream, {"clarify": None}))

    # 取满 1 帧（sql 帧）后再关
    _run_abort_after(service, take=1)

    assert len(service.chat_repository.turns) == 1, (
        "出数之后断开，这一轮是有效的，必须落库"
    )
    assert service.chat_repository.turns[0]["sql"] == "SELECT SUM(gmv) FROM dw_sales"


# ---------------------------------------------------------------------------
# ⑤ 客户端断开 → 审计必须有一行 outcome=disconnected
# ---------------------------------------------------------------------------


def test_disconnect_always_audits(monkeypatch, audit_spy):
    """断开时 chat_turn 可以不写，审计不能少——**不写 ≠ 不审计**。

    缺口 ② 的原样复现：修复前断开走 finally，既不落库也不审计，
    事后连"有人访问过这个会话"都查不到。
    """
    stream = _FakeStream([{"stage": "检索字段"}], step_delay=0.01)
    service = _make_service(monkeypatch, _FakeGraph(stream, {"clarify": None}))

    _run_abort_after(service, take=1)

    assert service.chat_repository.turns == [], "前提：这一轮不该落库（见 ③）"
    assert len(audit_spy) == 1, (
        f"断开必须写且只写一行审计，实际 {len(audit_spy)} 行：{audit_spy}"
    )
    assert audit_spy[0]["outcome"] == "disconnected", (
        f"断开的 outcome 应为 disconnected，实际 {audit_spy[0]['outcome']}"
    )
    assert audit_spy[0]["rejected_reason"] == "client_disconnect", (
        "断开的原因必须与 timeout 区分开——两者的处置完全不同"
    )
    assert audit_spy[0]["thread_id"] == "T-test"


def test_timeout_is_not_recorded_as_disconnect(monkeypatch, audit_spy):
    """服务端超时必须记成 timeout，不能记成 client_disconnect。

    与上一条成对，守的是「别把两种终止混成一种」：
      · timeout  → 服务端到点，**有 error 帧**、要写 chat_turn 的 error_text
      · 断开     → 客户端走了，服务端没机会说话
    两者如果都记成 disconnected，「服务端慢」与「用户不耐烦」就再也分不开，
    而这恰恰是判断该优化查询还是该调超时的唯一依据。

    超时走的是 `timed_out` 置位 + break 的正常路径，不抛异常，
    因此不需要模拟 aclose——这也正是它与断开能被区分的技术原因。
    """
    monkeypatch.setattr(qs, "_HEARTBEAT_INTERVAL", 0.02)
    monkeypatch.setattr(qs, "_TOTAL_TIMEOUT", 0.12)

    stream = _FakeStream([], forever=True)
    service = _make_service(monkeypatch, _FakeGraph(stream, {"clarify": None}))

    frames = _run(service)

    data = [json.loads(l[len("data: "):]) for raw in frames for l in raw.splitlines()
            if l.startswith("data: ")]
    assert any("error" in d for d in data), "超时必须推 error 帧"

    assert len(audit_spy) == 1
    assert audit_spy[0]["outcome"] == "timeout", (
        f"服务端超时的 outcome 应为 timeout，实际 {audit_spy[0]['outcome']}"
        "——记成 disconnected 会把「服务端慢」误标成「用户走了」"
    )
    assert audit_spy[0]["rejected_reason"] != "client_disconnect"

    # 超时这一轮**要**写 chat_turn（它有 error 要说），
    # 这与断开无产出时的「不写」形成对照
    assert len(service.chat_repository.turns) == 1, (
        "超时轮次必须落库：error_text 是这一轮唯一的结论"
    )
    assert "超时" in (service.chat_repository.turns[0]["error"] or "")


# ---------------------------------------------------------------------------
# ⑥ 反证：把「不写」这一条去掉 → ③ 必须变红
# ---------------------------------------------------------------------------


def test_counter_proof_without_condition_test3_fails(monkeypatch, audit_spy):
    """反证：`_should_persist_turn` 恒真时，`test_disconnect_without_output_writes_nothing`
    必须失败。

    做法不是让用户手改源码再跑一遍（那样"红没红"没人记得），
    而是在本测试里 monkeypatch 掉条件函数，把 ③ 的断言逻辑**原样重放**一遍，
    断言它此时会失败。

    如果哪天有人把条件删了、③ 却还绿着，说明 ③ 测的不是条件本身
    （比如它测的是 add_turn 被调没被调，而 add_turn 在别处也 return 了）。
    这条反证守的就是这个。
    """
    # 前提：条件函数此刻是"有判断"的
    assert qs._should_persist_turn(
        sql=None, error=None, clarify=None, disconnected=True
    ) is False, "前提不成立：条件函数此刻已经是恒真的，③ 测不到任何东西"

    # 打洞：恒真
    monkeypatch.setattr(qs, "_should_persist_turn", lambda **_kw: True)

    stream = _FakeStream([{"stage": "检索字段"}], step_delay=0.01)
    service = _make_service(monkeypatch, _FakeGraph(stream, {"clarify": None}))
    _run_abort_after(service, take=1)

    # 重放 ③ 的断言：此时它必须失败
    failed = service.chat_repository.turns == []
    assert not failed, (
        "反证失败：把「不写」条件去掉之后，③ 的断言仍然通过（turns 还是空的）——"
        "说明 ③ 测的不是 `_should_persist_turn`，它测不出这个条件被删掉"
    )
    assert len(service.chat_repository.turns) == 1


# ---------------------------------------------------------------------------
# ⑦ 假件签名必须接受 clarify_json（否则落库静默失败）
# ---------------------------------------------------------------------------


def test_fake_repos_accept_clarify_json_kwarg():
    """所有 `add_turn` 假件都必须能吃下 `clarify_json=` 关键字。

    这条是 2026-12-25 跑全量评测时**真出过的事故**换来的：
    `_persist_turn` 改成 `add_turn(..., clarify_json=clarify_json)` 之后，
    `eval/run_eval.py`、`tests/test_query_endpoint.py`、
    `tests/test_silent_termination.py` 三处假件的 `add_turn(self, *args)`
    没跟上，落库抛 `TypeError: got an unexpected keyword argument 'clarify_json'`。
    那个异常被 `_persist_turn` 的 `except Exception` 吞成一行 warning
    （"会话落库失败（不影响响应）"），于是**评测 40/41、单测全绿**，
    谁也没发现"落库"这件事其实一次都没成功。

    这正是本变更在治的病（写入契约形同虚设）换了个马甲又出现一次：
    代码在写库，但写库路径是死的，而所有门禁都绿。
    故此处不测行为，测**签名**：拿真 `ChatRepository.add_turn` 的参数名
    去卡假件，缺一个就红——比等某次评测日志里出现 warning 早得多。
    """
    import inspect

    from app.repositories.mysql.chat.chat_repository import ChatRepository

    real = set(inspect.signature(ChatRepository.add_turn).parameters)
    # self 之外的真参数，假件必须都能吃下（显式声明，或经 *args/**kwargs）
    required = real - {"self"}

    from eval.run_eval import _EvalChatRepository  # noqa: PLC0415
    from tests.test_query_endpoint import _FakeChatRepo as _EndpointFake  # noqa: PLC0415

    fakes = {
        "_FakeChatRepo(session_write)": _FakeChatRepo,
        "_EvalChatRepository": _EvalChatRepository,
        "_FakeChatRepo(test_query_endpoint)": _EndpointFake,
    }

    problems = []
    for label, cls in fakes.items():
        params = inspect.signature(cls.add_turn).parameters
        kinds = {p.kind for p in params.values()}
        takes_kwargs = inspect.Parameter.VAR_KEYWORD in kinds
        if takes_kwargs:
            continue
        missing = sorted(required - set(params))
        if missing:
            problems.append(f"{label}.add_turn 缺参数 {missing}（且没有 **kwargs）")

    assert not problems, (
        "以下假件的 add_turn 签名跟不上真仓储——落库会抛 TypeError "
        "并被 `_persist_turn` 吞成 warning，测试却全绿：\n  " + "\n  ".join(problems)
    )



# ---------------------------------------------------------------------------
# ⑧ 落库失败时计数 +1，且 SSE 不受影响
# ⑨ 计数为 0 时摘要不打印该行
# 这两条守的是 T2b：**让落库失败可见，但不改判定**。
# ---------------------------------------------------------------------------


class _BrokenChatRepo(_FakeChatRepo):
    """`add_turn` 必炸的仓储。用来制造「落库失败」。

    为什么让 `add_turn` 炸而不是让 `commit` 炸：真实事故发生的那次
    （`clarify_json` 签名漂移）正是 add_turn 抛 TypeError，且它在
    `get_or_create_conversation` 之后——能同时验证「会话建了但轮次没落」。
    """

    async def add_turn(self, *args, **kwargs):
        raise TypeError("_BrokenChatRepo.add_turn() got an unexpected keyword argument 'x'")


def _make_service_with(monkeypatch, fake_graph, repo):
    monkeypatch.setattr(qs, "graph", fake_graph)
    return qs.QueryService(
        llm=None,
        embedding_client=None,
        column_qdrant_repository=None,
        metric_qdrant_repository=None,
        value_es_repository=None,
        meta_mysql_repository=None,
        dw_mysql_repository=None,
        chat_repository=repo,
    )


def test_persist_failure_increments_counter_and_sse_unaffected(monkeypatch, audit_spy):
    """落库失败 → 计数 +1，且**客户端拿到的帧一个不少**。

    契约「写库失败只记日志，不影响 SSE」是这条测试的前提：
    改完之后仍然不能抛、不能少帧、不能多一个 error 帧。
    计数只是**附加**的事实记录，不是新行为。

    ⚠️ 这三件事必须一起断言，缺一条就守不住契约：
      · 计数 +1          —— 失败被看见了
      · 帧没少           —— 不影响 SSE
      · 没多出 error 帧   —— 落库失败不能变成对用户的报错
    """
    qs.reset_persist_failures()
    try:
        assert qs.get_persist_failures() == 0, "前提：计数从 0 开始"

        stream = _FakeStream([{"sql": "SELECT SUM(gmv) FROM dw_sales"}, {"result": [{"gmv": 1}]}])
        repo = _BrokenChatRepo()
        service = _make_service_with(monkeypatch, _FakeGraph(stream, {"clarify": None}), repo)

        frames = _run(service)

        data = [
            json.loads(line[len("data: "):])
            for raw in frames
            for line in raw.splitlines()
            if line.startswith("data: ")
        ]
        # ① 失败被记下来了
        assert qs.get_persist_failures() == 1, (
            f"落库失败应计数 1 次，实际 {qs.get_persist_failures()}"
        )
        # ② 帧没少：sql 与 result 都推给了客户端
        assert any("sql" in d for d in data), "落库失败不能把已产出的 sql 帧吞掉"
        assert any("result" in d for d in data), "落库失败不能把已产出的 result 帧吞掉"
        # ③ 没多出 error 帧：落库失败不是用户的错误
        assert not any("error" in d for d in data), (
            f"落库失败不能对用户报错（契约：不影响 SSE），实际帧：{data}"
        )
        # ④ 审计照常写：审计与会话表是两条路
        assert len(audit_spy) == 1
        assert audit_spy[0]["outcome"] == "ok", "落库失败不影响这一轮的结局"
    finally:
        qs.reset_persist_failures()


def test_persist_failure_counter_not_printed_when_zero(monkeypatch):
    """计数为 0 时，评测摘要**不**打印「会话落库」那一行。

    为什么这条要单独测：一个只在异常时出现的提示，最容易在实现时变成
    「每次都印，只是数值不同」。而每次评测都印一行「0 次失败」，等于
    训练读者忽略这一行——真出问题时同样会被忽略。

    **沉默即正常**：这个数不出现，就代表这一轮没有落库失败。
    """
    import io
    from contextlib import redirect_stdout

    import eval.run_eval as re_mod

    qs.reset_persist_failures()
    try:
        # 直接调摘要函数：它只依赖 records 与模块级计数，不碰库
        records = [
            {
                "id": "C01",
                "category": "chain",
                "question": "测试用问题",
                "known_fail": False,
                "passed": True,
                "n_pass": 1,
                "runs": 1,
                "flaky": False,
                "detail": "",
                "expected": [],
                "actual": [],
                "sql": "",
                "elapsed": 1.0,
                "round_marks": [True],
                "round_details": [""],
            }
        ]
        # 别真去写 eval/results/*.json：把落盘换到临时目录（这里只想看 stdout）
        monkeypatch.setattr(re_mod, "RESULTS_DIR", Path(_tmp_dir()))
        buf = io.StringIO()
        with redirect_stdout(buf):
            re_mod._print_report(records)
        out = buf.getvalue()

        assert "会话落库" not in out, (
            "计数为 0 时不得打印「会话落库」一行——每次评测都印等于让人忽略它。"
            f"实际输出：\n{out}"
        )

        # 阳性对照：把计数改成 3，同一函数必须打出这一行。
        # 没有这一半，上面那句「不打印」可以靠"永远不打印"通过。
        for _ in range(3):
            qs._count_persist_failure()
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            re_mod._print_report(records)
        out2 = buf2.getvalue()
        assert "会话落库    3 次失败" in out2, (
            f"计数为 3 时必须打印「会话落库    3 次失败」，实际输出：\n{out2}"
        )
    finally:
        qs.reset_persist_failures()


def _tmp_dir():
    """给 `_print_report` 一个可写的临时结果目录（它会写一份 JSON）。"""
    import tempfile

    return tempfile.mkdtemp(prefix="eval-report-")
