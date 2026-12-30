"""`conversation-storage#存储位置` 的四层验证（chat-storage-location-tests，2026-12-30）

契约（`openspec/specs/conversation-storage/spec.md:11-19`）：
  「存储位置 SHALL 使用独立 MySQL 库 `chat`，与 `meta`、`dw` 物理隔离，
    且只含两张表。」
  唯一 Scenario「读写只落 chat 库」：WHEN 会话被读取或写入
  THEN 只访问 `chat` 库，不向 `meta` 或 `dw` 写入任何会话数据。

── 为什么不能只写「SELECT COUNT(*) … = 2」──
`spec_verifiers.yaml:305-311` 曾明确拒绝过这种映射：那条 SQL 证明的是
「表在」，而需求要的是「读写只落 chat 库、不往 meta/dw 写」——用一个
「表存在」的判据冒充「不跨库写」，是假映射。

所以本文件分四层，每层各证一件事，而不是重复查一遍表在不在：
  ① ORM 层    —— 两张表只挂在 chat 自己的 `ChatBase` 上，不在 meta 的 `Base` 上
  ② 配置层    —— chat manager 绑定 `chat` 库，与 meta / dw 的 database 互不相同
  ③ 接线层    —— 会话入口（get_chat_session / get_chat_repository）只碰 chat manager，
                 QueryService 读历史 / 落库只走 self.chat_repository，不碰 meta/dw
  ④ 真库层    —— information_schema：会话表只在 chat；chat 库 BASE TABLE 正好 2 张；
                 meta/dw 里没有任何会话列（thread_id / turn_no）

── 覆盖边界（必须诚实写清，不夸大）──
这四层证明的是「**结构上只能走 chat** + **真库里 meta/dw 无会话表/列**」，
**不证明运行期绝无对 meta/dw 的会话写**——例如某个节点绕过 repository
直接用 meta session 写一条会话记录，这组测试看不见（要抓它得在三个
manager 上装审计 spy，本次未做）。这条边界同步写在 `spec_verifiers.yaml`
的 note 里，不藏在这里。

── 反证（逐个注入验证测试真的会红，均已实跑）──
  ① 把 Conversation 挂到 meta 的 Base（`conversation.py` 改继承）→ ① 红
  ② 把 chat manager 的配置改成 `app_config.db_meta` → ② 红
  ③ 把 get_chat_repository 的依赖改成 `Depends(get_meta_session)` → ③ 红
  ④ monkeypatch `_fetch_rows` 返回伪造的 meta 行 → ④ 红

── 连不上库就不红 ──
④ 走真库，但连不上时 `pytest.skip`（抄 `tests/test_disabled_metrics.py:63`
的写法）——换一台没起 MySQL 的机器，这个文件不该把整套测试拖红。
①②③ 完全不连库，任何机器都能跑。
"""

import asyncio
import inspect
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.clients import (  # noqa: E402
    chat_mysql_client_manager,
    dw_mysql_client_manager,
    meta_mysql_client_manager,
)
from app.conf.app_config import app_config  # noqa: E402
from app.repositories.mysql.chat.models import ChatTurn, Conversation  # noqa: E402
from app.repositories.mysql.chat.models.base import ChatBase  # noqa: E402


# ---------------------------------------------------------------------------
# ① ORM 层：两张表只在 ChatBase 上，不在 meta 的 Base 上
# ---------------------------------------------------------------------------


def test_orm_chat_tables_only_on_chat_base():
    """两张会话表必须挂在 chat 自己的 DeclarativeBase 上。

    证什么：
      · `ChatBase.metadata.tables` 正好是 `{"conversation", "chat_turn"}`
        —— `ensure_tables()` 走的就是 `ChatBase.metadata.create_all`，
        多一张表意味着往 chat 库里建了第三张表（违反「只含两张表」）；
        少一张意味着建表漏了。
      · 每张表的 `__table__.metadata` 就是 `ChatBase.metadata`（不是 meta 的 Base）。
      · meta 的 `Base.metadata` 里不含这两张表——meta 与 chat 的 Base 分离，
        是约束 S1「不得复用 meta 的 Base」的落点。

    为什么要先 import meta 的模型：`Base.metadata` 是懒注册的，
    不 import 时它是空的，断言「不含 conversation」会空转成永远绿。
    """
    import app.repositories.mysql.meta.models  # noqa: F401 —— 触发 meta 表注册
    from app.models.base import Base

    assert set(ChatBase.metadata.tables) == {"conversation", "chat_turn"}, (
        f"ChatBase.metadata 应正好含两张会话表，实际 {sorted(ChatBase.metadata.tables)}"
    )

    for model in (Conversation, ChatTurn):
        assert model.__table__.metadata is ChatBase.metadata, (
            f"{model.__name__} 必须挂在 ChatBase.metadata 上"
        )

    assert "conversation" not in Base.metadata.tables, "conversation 不得挂到 meta 的 Base"
    assert "chat_turn" not in Base.metadata.tables, "chat_turn 不得挂到 meta 的 Base"


# ---------------------------------------------------------------------------
# ② 配置层：chat manager 绑 chat 库，与 meta / dw 互不相同
# ---------------------------------------------------------------------------


def test_chat_manager_bound_to_distinct_chat_database():
    """三个 manager 各绑各的库；chat 的 database 必须是 `chat`。

    证什么：
      · `chat_mysql_client_manager.db_config.database == "chat"`
      · chat / meta / dw 三个 database 两两不同（物理隔离在配置层的落点）
      · 三个 manager 不共享同一个 `db_config` 对象（改一个不会串到另一个）
    """
    chat_db = chat_mysql_client_manager.db_config.database
    meta_db = meta_mysql_client_manager.db_config.database
    dw_db = dw_mysql_client_manager.db_config.database

    assert chat_db == "chat", f"chat manager 必须绑 chat 库，实际 {chat_db!r}"
    assert chat_db != meta_db, f"chat 与 meta 不能同库：{chat_db!r} == {meta_db!r}"
    assert chat_db != dw_db, f"chat 与 dw 不能同库：{chat_db!r} == {dw_db!r}"
    assert meta_db != dw_db, f"meta 与 dw 不能同库：{meta_db!r} == {dw_db!r}"

    assert chat_mysql_client_manager.db_config is not meta_mysql_client_manager.db_config
    assert chat_mysql_client_manager.db_config is not dw_mysql_client_manager.db_config


# ---------------------------------------------------------------------------
# ③ 接线层：会话入口只碰 chat manager；QueryService 读写只走 chat_repository
# ---------------------------------------------------------------------------


class _SpySessionFactory:
    """session_factory 的替身：被调用时往共享列表记一笔，并返回假 session 上下文。"""

    def __init__(self, label: str, calls: list[str]):
        self.label = label
        self._calls = calls

    def __call__(self):
        self._calls.append(self.label)
        return _FakeSessionCtx()


class _FakeSessionCtx:
    """实现 `async with factory() as session` 所需的两个魔术方法。"""

    def __init__(self):
        self.session = _FakeSession()

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeSession:
    async def commit(self):
        return None

    async def rollback(self):
        return None


class _ExplodingRepository:
    """meta / dw 仓储的替身：被访问任何属性就抛——证明接线没碰它们。"""

    def __getattr__(self, name):
        raise AssertionError(f"meta/dw 仓储被访问了：{name}")


def test_chat_wiring_only_touches_chat_manager(monkeypatch):
    """会话语义在接线层只连 chat manager，读写只走 chat_repository。

    证什么：
      1. 调 `get_chat_session()` 只触发 chat manager 的 session_factory，
         meta / dw 的工厂一次都没被调用；产出的是 chat 库的 session。
      2. `get_chat_repository` 声明的 session 依赖就是 `get_chat_session`
         （不是 meta/dw 的 session 依赖），且构造出的仓储持有传入的 session。
      3. `QueryService._load_chat_history` 与 `_persist_turn` 只调用
         `self.chat_repository`——传进去的 meta / dw 仓储一旦被碰就爆。
    """
    import app.api.dependencies as dep
    import app.services.query_service as qs

    calls: list[str] = []
    monkeypatch.setattr(
        chat_mysql_client_manager, "session_factory", _SpySessionFactory("chat", calls)
    )
    monkeypatch.setattr(
        meta_mysql_client_manager, "session_factory", _SpySessionFactory("meta", calls)
    )
    monkeypatch.setattr(
        dw_mysql_client_manager, "session_factory", _SpySessionFactory("dw", calls)
    )

    async def _take_first(agen):
        sess = await agen.__anext__()
        await agen.aclose()
        return sess

    session = asyncio.run(_take_first(dep.get_chat_session()))
    assert calls == ["chat"], f"get_chat_session 碰了非 chat 的 manager：{calls}"

    default = inspect.signature(dep.get_chat_repository).parameters["session"].default
    assert default.dependency is dep.get_chat_session, (
        "get_chat_repository 的 session 依赖必须声明为 get_chat_session"
    )
    repo = asyncio.run(dep.get_chat_repository(session))
    assert repo.session is session, "ChatRepository 必须持有传入的 session"
    assert calls == ["chat"], f"构造仓储不应再碰任何 manager：{calls}"

    class _ChatRepoSpy:
        def __init__(self):
            self.session = _FakeSession()
            self.recent: list[tuple] = []
            self.created: list[tuple] = []
            self.turns: list[tuple] = []

        async def get_recent_turns(self, thread_id, limit):
            self.recent.append((thread_id, limit))
            return []

        async def get_or_create_conversation(self, *args, **kwargs):
            self.created.append((args, kwargs))

        async def add_turn(self, *args, **kwargs):
            self.turns.append((args, kwargs))

    chat_repo = _ChatRepoSpy()
    svc = qs.QueryService(
        llm=None,
        embedding_client=None,
        column_qdrant_repository=None,
        metric_qdrant_repository=None,
        value_es_repository=None,
        meta_mysql_repository=_ExplodingRepository(),
        dw_mysql_repository=_ExplodingRepository(),
        chat_repository=chat_repo,
    )

    asyncio.run(svc._load_chat_history("T-loc"))
    assert chat_repo.recent == [("T-loc", 5)], (
        f"_load_chat_history 应只调 chat_repository.get_recent_turns，实际 {chat_repo.recent}"
    )

    asyncio.run(
        svc._persist_turn(
            "T-loc",
            "2026 年 11 月销售额是多少",
            "SELECT 1",
            [],
            None,
            identity={"user_id": "u_test", "org_paths": ["/hq/store01"]},
        )
    )
    assert len(chat_repo.created) == 1, "_persist_turn 应经 chat_repository 建/取会话"
    assert len(chat_repo.turns) == 1, "_persist_turn 应经 chat_repository 落一轮"


# ---------------------------------------------------------------------------
# ④ 真库层：information_schema 的负向断言（连不上 skip）
# ---------------------------------------------------------------------------


def _url(cfg) -> str:
    return (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )


def _fetch_rows(cfg, sql: str) -> list[tuple]:
    """跑一条只读 SQL 返回全部行；连不上库时 pytest.skip（换机器不能红）。"""

    async def _go():
        engine = create_async_engine(_url(cfg), pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql))
                return [tuple(row) for row in result.fetchall()]
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_go())
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"连不上 MySQL，跳过（{type(exc).__name__}: {str(exc)[:120]}）")


def test_information_schema_conversation_lives_only_in_chat_db():
    """真库里：会话表只在 chat 库，chat 只含 2 张表，meta/dw 无会话列。

    这是对「表在」那条被拒判据的**加固版**：
      · 不仅数得到 2 行，还要断言这两行全部落在 chat（哪里都没有 meta/dw 的副本）；
      · chat 库 BASE TABLE 数正好 2（多一张就是「只含两张表」被破坏）；
      · meta/dw 里连 thread_id / turn_no 这类会话列都没有（负向侧）。

    ⚠️ 仍不证明运行期不会往 meta/dw 写会话——那要运行期 spy，见文件头边界声明。
    """
    cfg = app_config.db_chat

    rows = _fetch_rows(
        cfg,
        "SELECT table_schema, table_name FROM information_schema.tables "
        "WHERE table_schema IN ('chat','meta','dw') "
        "  AND table_name IN ('conversation','chat_turn')",
    )
    assert len(rows) == 2, f"会话表应恰好出现 2 次（都在 chat），实际 {rows}"
    schemas = {str(r[0]).lower() for r in rows}
    assert schemas == {"chat"}, f"会话表只应落在 chat 库，实际出现在 {schemas}"
    names = {str(r[1]).lower() for r in rows}
    assert names == {"conversation", "chat_turn"}, f"表名应与契约一致，实际 {names}"

    n_chat_tables = _fetch_rows(
        cfg,
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = 'chat' AND table_type = 'BASE TABLE'",
    )[0][0]
    assert int(n_chat_tables) == 2, f"chat 库应只含 2 张表，实际 {n_chat_tables}"

    n_cross_cols = _fetch_rows(
        cfg,
        "SELECT COUNT(*) FROM information_schema.columns "
        "WHERE table_schema IN ('meta','dw') "
        "  AND column_name IN ('thread_id','turn_no')",
    )[0][0]
    assert int(n_cross_cols) == 0, (
        f"meta/dw 不应有任何会话列（thread_id/turn_no），实际命中 {n_cross_cols}"
    )
