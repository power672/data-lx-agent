"""会话归属校验路由测试（M1b-3，tasks 5.3 / 5.4 / 5.5 / 6.2 / 8.3 / 8.4）

要证明的事：归属判定真的发生在**路由层**，而不是只写在仓储里。

为什么用 TestClient 而不是直接调函数：
「越权返回 404」是 HTTP 语义。直接调 handler 只能看到它 raise 了
某个 HTTPException，"状态码是多少" 要靠人肉读代码；TestClient 走完
完整的依赖注入 + 异常处理器，断言的是客户端真正收到的字节。

为什么自签 token 而不是覆盖 get_identity：
覆盖掉身份依赖，测的就是「覆盖后的分支」，鉴权链本身没被走到。
这里用 app_config 里的真密钥签 HS256，让 get_identity 真解析一遍——
顺带把「身份能从 header 传到路由」这件事也覆盖了。

为什么假仓储：
真仓储要连 MySQL。本文件的断言对象是归属判定逻辑，不是 SQL 正确性
（那由 tasks 1.x 的迁移验证与 pytest 里的仓储测试负责）。
假仓储只实现路由会调用的 4 个方法，其余留给真实现。
"""

import asyncio
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_chat_repository, get_query_service
from app.conf.app_config import app_config
from app.repositories.mysql.chat.chat_repository import MISSING
from app.repositories.mysql.chat.models import Conversation
from main import app

_SECRET = app_config.auth.jwt_secret

# 两个 persona：A 是普通门店用户，B 是另一个普通用户，hq 是总部（可见全部）
_USER_A = "u_store_a"
_USER_B = "u_store_b"
_HQ = "u_hq"

# 三个会话：A 的、B 的、无主的（模拟 33 条 owner_id 为 NULL 的历史数据）
_TID_A = "thread-a"
_TID_B = "thread-b"
_TID_NULL = "thread-null"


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


def _header(user_id: str, role: str = "store", org_path: str = "/hq/cs/store01") -> dict:
    return {"Authorization": f"Bearer {_token(user_id, role, org_path)}"}


# ── 假仓储 ────────────────────────────────────────────────────────────────


class _FakeSession:
    """只提供路由用到的 session.get(Conversation, thread_id)。

    路由里直接 `repo.session.get(Conversation, thread_id)` 取会话
    （get_conversation / delete_conversation 都是如此），所以替身必须有
    session.get，且签名要能接 (Model, pk) 两个位置参数。
    """

    def __init__(self, store: dict):
        self._store = store
        self.committed = 0

    async def get(self, model, pk):
        return self._store.get(pk)

    async def commit(self):
        self.committed += 1


class _FakeChatRepository:
    """范围最小：只实现被测路由调用的方法，行为与真实现保持语义一致。"""

    def __init__(self, store: dict):
        self._store = store
        self.session = _FakeSession(store)
        self.deleted: list[str] = []
        # 记录最后一次 list 的过滤参数，用来断言 hq 传的是 None
        self.last_owner_filter = "<unset>"

    async def list_conversations(self, limit: int = 50, owner_id: str | None = None):
        self.last_owner_filter = owner_id
        rows = []
        for tid, conv in self._store.items():
            if owner_id is not None and conv.owner_id != owner_id:
                continue
            rows.append(
                {
                    "thread_id": tid,
                    "title": conv.title,
                    "updated_at": conv.updated_at,
                    "turn_count": 1,
                }
            )
        return rows

    async def get_turns(self, thread_id: str):
        return []

    async def get_conversation_owner(self, thread_id: str):
        conv = self._store.get(thread_id)
        if conv is None:
            return MISSING
        return conv.owner_id

    async def delete_conversation(self, thread_id: str):
        self.deleted.append(thread_id)
        self._store.pop(thread_id, None)


class _ExplodingQueryService:
    """QueryService 替身：一旦被调用就报错。

    这是 5.5 的关键断言手段——「404 且不写入」里的「不写入」等价于
    「SSE 生成器根本没被创建」。若放行，路由会构造 StreamingResponse，
    调用 service.query(...)；我们让它在被调用时立刻断言失败，
    比事后查库更能证明「一个字节都没流出去」。
    """

    def __init__(self):
        self.called = 0

    def query(self, *args, **kwargs):
        self.called += 1
        raise AssertionError("越权请求不得进入 SSE 生成器")


def _conv(thread_id: str, title: str, owner_id: str | None) -> Conversation:
    """构造 ORM 实例（不落库）。时间字段给固定值，避免 None 让序列化报错。"""
    from datetime import datetime

    now = datetime(2026, 12, 14, 10, 0, 0)
    return Conversation(
        thread_id=thread_id,
        title=title,
        owner_id=owner_id,
        org_path_snapshot=None,
        created_at=now,
        updated_at=now,
    )


@pytest.fixture()
def store() -> dict:
    return {
        _TID_A: _conv(_TID_A, "A 的会话", _USER_A),
        _TID_B: _conv(_TID_B, "B 的会话", _USER_B),
        _TID_NULL: _conv(_TID_NULL, "历史无主会话", None),
    }


@pytest.fixture()
def fake_repo(store):
    return _FakeChatRepository(store)


@pytest.fixture()
def client(fake_repo):
    """挂上假仓储的 TestClient。

    不用 `with TestClient(app)`：那会触发 lifespan，真连 Qdrant / ES / MySQL。
    这里只测路由，不需要那些连接。
    """
    app.dependency_overrides[get_chat_repository] = lambda: fake_repo
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_chat_repository, None)


@pytest.fixture()
def audit_calls(monkeypatch):
    """截获 audit 调用，用于断言拒绝被记录。审计本身只写日志，无外部依赖。"""
    calls: list[dict] = []

    def _fake_audit(**kwargs):
        calls.append(kwargs)

    # audit 是"from app.core.audit import audit"导入到各路由模块的名字绑定，
    # 因此需要同时替换两个路由模块里的引用，只 patch 源模块不够。
    monkeypatch.setattr("app.api.routers.conversation_router.audit", _fake_audit)
    monkeypatch.setattr("app.api.routers.query_router.audit", _fake_audit)
    return calls


# ── 5.2 列表按 owner 过滤 ────────────────────────────────────────────────


def test_list_only_own(client):
    """普通角色只看到自己的会话：A 的列表里没有 B、也没有无主会话。"""
    resp = client.get("/api/conversations", headers=_header(_USER_A))

    assert resp.status_code == 200
    ids = [row["thread_id"] for row in resp.json()]
    assert ids == [_TID_A], f"只应看到自己的会话，实际 {ids}"


def test_list_hq_sees_all(client, fake_repo):
    """hq 不过滤：三类会话全部可见，且过滤参数必须是 None（不是空串）。"""
    resp = client.get("/api/conversations", headers=_header(_HQ, role="hq", org_path="/hq"))

    assert resp.status_code == 200
    ids = {row["thread_id"] for row in resp.json()}
    assert ids == {_TID_A, _TID_B, _TID_NULL}
    assert fake_repo.last_owner_filter is None, (
        "hq 必须传 None；传 '' 会退化成『只看无主会话』，语义完全相反"
    )


# ── 5.3 详情接口返回 404 ────────────────────────────────────────────────


def test_get_own_ok(client):
    """自己的会话正常返回（先证明放行路径没被误伤）。"""
    resp = client.get(f"/api/conversations/{_TID_A}", headers=_header(_USER_A))
    assert resp.status_code == 200
    assert resp.json()["thread_id"] == _TID_A


def test_get_other_404(client, audit_calls):
    """读他人会话 → 404（而非 403），且原因记为 not_owner。"""
    resp = client.get(f"/api/conversations/{_TID_B}", headers=_header(_USER_A))

    assert resp.status_code == 404
    assert resp.json()["detail"] == "会话不存在"
    rej = [c for c in audit_calls if c.get("rejected_reason") == "not_owner"]
    assert rej, f"越权必须留审计，实际 {audit_calls}"
    assert rej[0]["thread_id"] == _TID_B
    assert rej[0]["thread_owner"] == _USER_B, "审计要记库里的真实归属，不是访问者身份"


def test_get_null_owner_404_for_non_hq(client):
    """无主的历史会话：非 hq 一律 404（NULL 不等于公共可读）。"""
    resp = client.get(f"/api/conversations/{_TID_NULL}", headers=_header(_USER_A))

    assert resp.status_code == 404
    assert resp.json()["detail"] == "会话不存在"


def test_get_null_owner_ok_for_hq(client):
    """同一个无主会话，hq 可以读——证明 404 来自归属判定而非"会话不存在"。"""
    resp = client.get(
        f"/api/conversations/{_TID_NULL}", headers=_header(_HQ, role="hq", org_path="/hq")
    )
    assert resp.status_code == 200


def test_get_missing_404(client):
    """不存在的 thread 也是同一个 404 文案：与「无权限」不可区分。"""
    resp = client.get("/api/conversations/thread-not-exist", headers=_header(_USER_A))

    assert resp.status_code == 404
    assert resp.json()["detail"] == "会话不存在"


# ── 5.4 删除接口：404 且数据仍在 ────────────────────────────────────────


def test_delete_other_404_and_survives(client, store, fake_repo):
    """删他人会话 → 404，且会话确实没被删（拒绝要发生在删除之前）。"""
    resp = client.delete(f"/api/conversations/{_TID_B}", headers=_header(_USER_A))

    assert resp.status_code == 404
    assert _TID_B in store, "越权删除被拒后，会话必须仍在库里"
    assert fake_repo.deleted == [], "不得先删后判；delete_conversation 不应被调用"


def test_delete_own_ok(client, store, fake_repo):
    """自己的会话可以删（放行路径）。"""
    resp = client.delete(f"/api/conversations/{_TID_A}", headers=_header(_USER_A))

    assert resp.status_code == 200
    assert resp.json() == {"deleted": True, "thread_id": _TID_A}
    assert fake_repo.deleted == [_TID_A]
    assert _TID_A not in store


# ── 5.5 /api/query 归属校验 ─────────────────────────────────────────────


def test_query_other_thread_404(client, fake_repo, audit_calls):
    """续写他人会话 → 404，且**不进入 SSE 生成器**（一个字节都不流出去）。

    「不写入」的等价断言是「生成器没被创建」：落库发生在生成器内部，
    生成器没跑，就不可能有写入。
    """
    service = _ExplodingQueryService()
    app.dependency_overrides[get_query_service] = lambda: service
    try:
        resp = client.post(
            "/api/query",
            json={"query": "继续问", "thread_id": _TID_B},
            headers=_header(_USER_A),
        )
    finally:
        app.dependency_overrides.pop(get_query_service, None)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "会话不存在"
    assert service.called == 0, "越权请求绝不能进入 SSE 生成器（否则已开始落库）"
    assert [c for c in audit_calls if c.get("rejected_reason") == "not_owner"]


def test_query_new_thread_allowed(client):
    """新会话（thread 不存在）必须放行：归属在首次写入时建立。

    这是哨兵 MISSING 存在的理由——若把「不存在」和「无主」都当成
    owner_id=None，新会话会被判为无主会话而一律 404，功能直接不可用。
    """

    class _OkService:
        def query(self, *args, **kwargs):
            async def _gen():
                yield "data: {\"ok\": true}\n\n"

            return _gen()

    app.dependency_overrides[get_query_service] = lambda: _OkService()
    try:
        resp = client.post(
            "/api/query",
            json={"query": "第一个问题", "thread_id": "thread-brand-new"},
            headers=_header(_USER_A),
        )
    finally:
        app.dependency_overrides.pop(get_query_service, None)

    assert resp.status_code == 200


# ── 鉴权本身：没有 token 一律 401（不计入越权口径）─────────────────────


def test_no_token_401(client):
    """无 Authorization → 401，且不是 404：归属校验排在鉴权之后。"""
    resp = client.get("/api/conversations")
    assert resp.status_code == 401


# ── 6.2 已存在的无主会话不被自动认领 ────────────────────────────────────


def test_existing_null_not_claimed():
    """写入一条已存在的 NULL 会话，不得把访问者写成它的 owner。

    这一条守住的是「认领」的边界：认领只在**本次请求创建了该会话**时发生。
    若 get_or_create_conversation 在"已存在"分支里也回写 owner_id，
    那么任何知道 thread_id 的人（比如 hq，它能合法访问全部无主会话）
    一次请求就能把历史数据据为己有——这正是 design.md §3 要排除的路径。

    用假 session 而非真库：被测的是分支行为，不是 SQL。
    """

    class _ExistingSession:
        def __init__(self, conv):
            self._conv = conv
            self.added = []
            self.flushed = 0

        async def get(self, model, pk):
            return self._conv

        def add(self, obj):
            self.added.append(obj)

        async def flush(self):
            self.flushed += 1

    from app.repositories.mysql.chat.chat_repository import ChatRepository

    existing = _conv(_TID_NULL, "历史无主会话", None)
    session = _ExistingSession(existing)
    repo = ChatRepository(session)

    conv = asyncio.run(
        repo.get_or_create_conversation(
            _TID_NULL,
            "不该生效的标题",
            owner_id=_HQ,
            org_path_snapshot="/hq",
        )
    )

    assert conv is existing, "已存在会话必须原样返回"
    assert conv.owner_id is None, "已存在的 NULL 会话不得被本次请求认领"
    assert conv.org_path_snapshot is None, "标题/快照同样不得回写"
    assert conv.title == "历史无主会话", "已存在会话的标题不得被覆盖"
    assert session.added == [], "已存在时不得新增行"


def test_new_conversation_claims_owner():
    """新会话（库里没有）→ 写入 owner_id 与 org_path_snapshot（6.1 正向）。"""

    class _EmptySession:
        def __init__(self):
            self.added = []

        async def get(self, model, pk):
            return None

        def add(self, obj):
            self.added.append(obj)

        async def flush(self):
            pass

    from app.repositories.mysql.chat.chat_repository import ChatRepository

    session = _EmptySession()
    repo = ChatRepository(session)

    conv = asyncio.run(
        repo.get_or_create_conversation(
            "thread-new", "首问前二十字", owner_id=_USER_A,
            org_path_snapshot="/hq/cs/store01",
        )
    )

    assert conv.owner_id == _USER_A
    assert conv.org_path_snapshot == "/hq/cs/store01"
    assert session.added == [conv], "新会话必须落一行"

