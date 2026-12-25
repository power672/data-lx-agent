"""`/api/query` 端点契约测试（第 5 项 · 让评测看见服务层）

要证明的事：**从 HTTP 入口到 SSE 字节，这条链路没有在某处把帧吞掉。**

为什么需要一层端点测试（图里测不到的东西）：
`tests/test_silent_termination.py` 直调 `QueryService.query`，验证的是生成器
「推出了什么帧」，但它绕过了 `query_router`、`StreamingResponse`、中间件栈。
以下四件事**只在 HTTP 层成立**，任何 service 层测试都覆盖不到：

  1. `/api/query` 挂没挂上（路由注册漏了，service 再正确也没用）
  2. `media_type` 是不是 `text/event-stream`（写错就成了普通 JSON）
  3. `Authorization` 是否真的从 header 一路传到 service（鉴权链）
  4. **图抛异常时 HTTP 状态仍是 200** —— service 模块 docstring 第 5-6 行
     明说「绝不让 FastAPI 抛 500 导致 HTTP 连接断开」，但此前从未有测试
     从 HTTP 层验证过这一点（本文件第 8 条）。

为什么不测 chunk 时序：
进程内 ASGI 传输（`TestClient` 与 `httpx.ASGITransport` 实测一致）会把整个
`StreamingResponse` 缓冲完再一次性交出，chunk 边界不存在。因此本文件**不含
任何依赖「第 N 块什么时候到」的断言**——那类断言在进程内必然假通过。
时序与心跳的回归测试留在 `test_silent_termination.py`，位置是对的。

为什么用假 graph 而不覆盖 `get_query_service` 之外的依赖：
- `qs.graph` 用 monkeypatch 换掉模块级变量（与 test_silent_termination 同一手法），
  于是**真的 QueryService 会跑**，序列化(`_sse_data`)、异常兜底、clarify 补发
  这些逻辑全部真实执行——这正是本文件要看的。
- 只覆盖 `get_chat_repository`（归属校验要查库），不覆盖 `get_identity`
  （覆盖了就测不到鉴权链，见 test_owner_scope.py 模块 docstring 第 10-13 行）。

不连库、不调 LLM：假 graph 不消费 context 里的任何仓储。
"""

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

import app.services.query_service as qs
from app.api.dependencies import get_chat_repository, get_query_service
from app.conf.app_config import app_config
from app.repositories.mysql.chat.chat_repository import MISSING
from main import app

_SECRET = app_config.auth.jwt_secret

_USER_A = "u_store_a"
_USER_B = "u_store_b"
_TID = "thread-endpoint"


# ── token（照抄 tests/test_owner_scope.py 的做法）──────────────────────────


def _token(user_id: str, role: str = "store", org_path: str = "/hq/cs/store01") -> str:
    """按真实 claim 结构签 token（必需 claim 见 app.core.auth._REQUIRED_CLAIMS）。"""
    return jwt.encode(
        {
            "sub": user_id,
            "role": role,
            "org_path": org_path,
            "exp": int(time.time()) + 3600,
        },
        _SECRET,
        algorithm="HS256",
    )


def _header(user_id: str = _USER_A, role: str = "store", org_path: str = "/hq/cs/store01"):
    return {"Authorization": f"Bearer {_token(user_id, role, org_path)}"}


# ── 假件 ──────────────────────────────────────────────────────────────────


class _FakeStream:
    """按脚本吐 chunk 的假 graph 流（`QueryService.query` 只要求 __anext__）。"""

    def __init__(self, chunks, raise_after=None):
        self._chunks = list(chunks)
        # raise_after=N：吐完 N 个 chunk 后抛异常，模拟「图执行中途炸了」
        self._raise_after = raise_after
        self._n = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._raise_after is not None and self._n >= self._raise_after:
            raise RuntimeError("图执行炸了（测试注入）")
        if not self._chunks:
            raise StopAsyncIteration
        self._n += 1
        return self._chunks.pop(0)

    async def aclose(self):
        return None


class _FakeState:
    def __init__(self, values):
        self.values = values


class _FakeGraph:
    """替身 graph：`astream`→假流，`aget_state`→指定最终状态（供 clarify 补发）。"""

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
    """假 chat 仓储，行为与真实现语义一致（归属查得到/查不到）。"""

    def __init__(self, owners: dict):
        self._owners = owners
        self.session = _FakeSession()
        self.turns: list[tuple] = []

    async def get_recent_turns(self, _thread_id, _limit):
        return []

    async def get_conversation_owner(self, thread_id: str):
        return self._owners.get(thread_id, MISSING)

    async def get_or_create_conversation(self, *_args, **_kwargs):
        return None

    async def add_turn(self, *args, **kwargs):
        # **kwargs 不能省：`_persist_turn` 用 `clarify_json=` 关键字传参。
        # 漏了它，落库会抛 TypeError 并被吞成一行 warning，
        # 本文件却照样绿——那是一层静默的假通过。
        self.turns.append(args)


@pytest.fixture()
def fake_repo() -> _FakeChatRepo:
    """`_TID` 归 _USER_A；`_TID_B` 归 _USER_B（用于越权用例）。"""
    return _FakeChatRepo({_TID: _USER_A, "thread-b": _USER_B})


@pytest.fixture()
def client(fake_repo):
    """挂假仓储的 TestClient，且 `/api/query` 的依赖链整体短路。

    不用 `with TestClient(app)`：那会触发 lifespan，真连 Qdrant / ES / MySQL。
    本文件只测路由与 SSE 契约，不需要那些连接。

    为什么要覆盖 `get_query_service` 而不是只覆盖仓储：
    `get_query_service` 的依赖链里有 `get_llm_client`，它要求 `LLM_API_KEY`
    环境变量，缺了直接 RuntimeError（见 `app/agent/llm.py:21`，刻意快速失败
    而非降级）。本文件不碰 LLM，所以短路这条注入链——**但交出去的仍是真正的
    `QueryService` 实例**，只有它的 8 个构造参数是空件。

    这一点不能省：本文件要验证的序列化(`_sse_data`)、异常兜底、clarify 补发
    全在 `QueryService.query` 内部。若换成一个假的 service（像
    `test_owner_scope.py` 的 `_ExplodingQueryService` 那样），测的就只是
    "路由把生成器的字节原样转发"，等于什么都没测。
    """
    real_service = qs.QueryService(
        llm=None,
        embedding_client=None,
        column_qdrant_repository=None,
        metric_qdrant_repository=None,
        value_es_repository=None,
        meta_mysql_repository=None,
        dw_mysql_repository=None,
        chat_repository=fake_repo,
    )
    app.dependency_overrides[get_chat_repository] = lambda: fake_repo
    app.dependency_overrides[get_query_service] = lambda: real_service
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_chat_repository, None)
        app.dependency_overrides.pop(get_query_service, None)


@pytest.fixture()
def use_graph(monkeypatch):
    """把模块级 graph 换成假件，返回一个安装函数。

    只换 `qs.graph`——`QueryService` 本身是真的，因此 `_sse_data` 的序列化、
    异常兜底、clarify 补发全部真实执行。
    """

    def _install(stream, final_values=None):
        fake = _FakeGraph(stream, final_values)
        monkeypatch.setattr(qs, "graph", fake)
        return fake

    return _install


def _post(client, query="2026 年 11 月销售额是多少", thread_id=_TID, headers=None):
    return client.post(
        "/api/query",
        json={"query": query, "thread_id": thread_id},
        headers=headers if headers is not None else _header(),
    )


# ── 1. 正常查询 ───────────────────────────────────────────────────────────


def test_normal_query_returns_sse_result(client, use_graph):
    """200 + `text/event-stream` + 响应体含 result 帧。

    三条一起断言的顺序有意义：状态码说明路由通了，content-type 说明
    StreamingResponse 的 media_type 没被写坏（写成默认 application/json
    前端就不会按流处理），body 说明帧真的推出来了。
    """
    use_graph(
        _FakeStream([
            {"stage": "路由与检索"},
            {"sql": "SELECT 1 AS a"},
            {"result": {"rows": [{"a": 1}]}},
        ])
    )

    resp = _post(client)

    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"], (
        f"media_type 必须是 event-stream，实际 {resp.headers.get('content-type')}"
    )
    assert 'data: {"result"' in resp.text, f"必须推出 result 帧，实际 {resp.text!r}"


# ── 2 / 3. 鉴权 ───────────────────────────────────────────────────────────


def test_no_token_401(client):
    """无 Authorization → 401，且响应体不含任何 SSE 帧。

    「不含 data:」是这条的关键：401 也必须是完整 JSON 响应，
    不能先建立 SSE 流再报错（那样客户端已经拿到 200 了）。
    """
    resp = _post(client, headers={})

    assert resp.status_code == 401
    assert "data:" not in resp.text


def test_bad_token_401(client):
    """坏 token（格式非法）→ 401，同样不吐 SSE 帧。"""
    resp = _post(client, headers={"Authorization": "Bearer not-a-jwt"})

    assert resp.status_code == 401
    assert "data:" not in resp.text


# ── 4. 越权会话 ───────────────────────────────────────────────────────────


def test_other_thread_404_no_sse_bytes(client):
    """越权会话 → 404 + `detail="会话不存在"` + **零 SSE 字节**。

    `_TID_B` 归 _USER_B，_USER_A 去续写。归属校验发生在 StreamingResponse
    构造**之前**，所以这里是普通 JSON 404，一个 data: 都不该有。
    """
    resp = _post(client, thread_id="thread-b")

    assert resp.status_code == 404
    assert resp.json()["detail"] == "会话不存在"
    assert "data:" not in resp.text, "越权必须在建流之前拦下，不得流出任何字节"


# ── 5. X-Request-ID 回写 ──────────────────────────────────────────────────


def test_request_id_header_on_query(client, use_graph):
    """`/api/query` 响应头有合法 UUID 的 X-Request-ID。

    已有 `test_request_id.py` 只覆盖 `/health`。流式端点更容易漏——中间件
    拿到的是 `StreamingResponse`，头必须在建流时写入才有意义（流开始后
    再加头对客户端无效）。
    """
    use_graph(_FakeStream([{"result": {"rows": [{"a": 1}]}}]))

    resp = _post(client)

    rid = resp.headers.get("X-Request-ID")
    assert rid, "缺少 X-Request-ID 响应头"
    uuid.UUID(rid)  # 非法 UUID 会抛 ValueError，本身就是断言


# ── 6. CORS 预检 ──────────────────────────────────────────────────────────


def test_cors_preflight_echoes_origin(client):
    """OPTIONS 预检 → `access-control-allow-origin` 回显白名单 origin。

    前端走 Vite 代理（同源）时 CORS 不参与，所以这条从未被真实请求覆盖过。
    一旦有人把 `main.py` 里的 CORS 配置删掉，只有直连场景才会暴露——
    而那时用户已经报障了。
    """
    resp = client.options(
        "/api/query",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


# ── 7. clarify 能从端点出来 ───────────────────────────────────────────────


def test_clarify_frame_reaches_client(client, use_graph):
    """clarify（指标全剔后的反问）必须能从端点出去。

    这条钉的是**上游正确性**：`_clarify_payload` 从 final_state 补发 clarify，
    是 service 层的一处「非 chunk 帧」。若这段逻辑坏了，`test_silent_termination`
    看不到（它测的是 error 路径），前端更看不到（`useSSE.ts` 压根不认 clarify，
    见 roadmap/11 待升级项）。这里断言的是「后端确实把它推出来了」。

    注意帧的结构是嵌套对象 `{"clarify": {"message": ..., "dropped": [...]}}`，
    不是 `{"clarify": "文案"}`——按后者断言会永远失败。
    """
    use_graph(
        _FakeStream([{"stage": "按需过滤指标"}]),
        final_values={"clarify": "未找到可用指标，请换个说法", "dropped_metrics": ["毛利率"]},
    )

    resp = _post(client)

    assert resp.status_code == 200
    assert 'data: {"clarify": {"message"' in resp.text, (
        f"clarify 帧必须推出且是嵌套结构，实际 {resp.text!r}"
    )


# ── 8. 图抛异常仍是 200 + error 帧（不是 500）─────────────────────────────


def test_graph_exception_is_200_with_error_frame(client, use_graph):
    """图执行中途抛异常 → **HTTP 200** + error 帧，绝不是 500。

    这是本文件最有价值的一条。`app/services/query_service.py` 模块 docstring
    第 5-6 行明确承诺：

        异常兜底：捕获一切异常（LangGraph 校验错误 / LLM 超时等），
        统一 yield error，绝不让 FastAPI 抛 500 导致 HTTP 连接断开。

    但此前没有任何测试从 HTTP 层验证过它——`test_silent_termination.py` 直调
    生成器，观测不到状态码。这条测试把「docstring 的承诺」变成可执行的契约：
    若有人在 `except` 分支里改成 `raise`（或加 `raise HTTPException(500)`），
    客户端就会看到 500 且流被掐断，而这正是 12-18 那次要避免的形态。

    反证做法（见交付说明 D）：把 service 的 `except` 改成 `raise`，
    这条必须 FAIL 并报出 500。
    """
    use_graph(_FakeStream([{"stage": "执行SQL并返回结果"}], raise_after=1))

    resp = _post(client)

    assert resp.status_code == 200, (
        f"图抛异常不得变成 HTTP {resp.status_code}——service 承诺兜底为 error 帧"
    )
    assert 'data: {"error"' in resp.text, f"必须推出 error 帧，实际 {resp.text!r}"
    assert "图执行炸了（测试注入）" in resp.text, "error 帧要带真实原因，不能是泛化文案"
