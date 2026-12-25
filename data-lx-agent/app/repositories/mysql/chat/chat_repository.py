"""chat 库（会话数据）数据访问层

约束 S1：会话数据独立成 chat 库，与 meta（元数据）/ dw（数仓只读）隔离。
提供会话与轮次的读写，供 QueryService 持久化多轮对话。

方法语义见 openspec/changes/persist-conversations/specs/s1-chat-store.md。
"""

import json
from datetime import datetime
from typing import Literal, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.mysql.chat.models import ChatTurn, Conversation
from app.repositories.mysql.chat.models.base import ChatBase

# get_conversation_owner 的哨兵：区分「会话不存在」与「存在但无主」
MISSING = "__missing__"


class ChatRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def ensure_tables(self):
        """幂等建表（conversation / chat_turn）。"""
        await self.session.run_sync(
            lambda sync_session: ChatBase.metadata.create_all(sync_session.bind)
        )

    async def get_or_create_conversation(
        self,
        thread_id: str,
        title: str,
        owner_id: str | None = None,
        org_path_snapshot: str | None = None,
    ) -> Conversation:
        """按 thread_id 取会话；不存在则插入（title 默认首轮问题前 20 字）。

        M1b-3：新建时写入 owner_id 与 org_path_snapshot。
        **已存在的会话原样返回，不覆盖 owner_id**——否则任何知道 thread_id
        的人都能把别人的会话认领成自己的（约束见 design.md §3）。
        """
        conv = await self.session.get(Conversation, thread_id)
        if conv is None:
            conv = Conversation(
                thread_id=thread_id,
                title=title,
                owner_id=owner_id,
                org_path_snapshot=org_path_snapshot,
            )
            self.session.add(conv)
            await self.session.flush()
        return conv

    async def list_conversations(
        self, limit: int = 50, owner_id: str | None = None
    ) -> list[dict]:
        """按 updated_at 倒序返回会话摘要（thread_id/title/updated_at/turn_count）。

        owner_id 为 None → 不过滤（hq 视角，可见全部）；
        否则只返回该用户自己的会话。
        """
        stmt = (
            select(
                Conversation.thread_id,
                Conversation.title,
                Conversation.updated_at,
                func.count(ChatTurn.id).label("turn_count"),
            )
            .outerjoin(ChatTurn, ChatTurn.thread_id == Conversation.thread_id)
            .group_by(
                Conversation.thread_id,
                Conversation.title,
                Conversation.updated_at,
            )
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
        )
        if owner_id is not None:
            stmt = stmt.where(Conversation.owner_id == owner_id)
        result = await self.session.execute(stmt)
        return [dict(row) for row in result.mappings().fetchall()]

    async def get_conversation_owner(
        self, thread_id: str
    ) -> str | None | Literal["__missing__"]:
        """返回会话归属：owner_id（可能为 None）或哨兵 MISSING（会话不存在）。

        用哨兵而非直接返回 None，是因为两者语义不同、后续处理也不同：
        不存在 → 新会话，放行（首次写入会建）；
        存在但无主 → 历史数据，非 hq 一律 404。
        合并成一个 None 会让「新会话」被误判为「无主会话」而拒绝。
        """
        conv = await self.session.get(Conversation, thread_id)
        if conv is None:
            return MISSING
        return conv.owner_id

    async def get_turns(self, thread_id: str) -> list[ChatTurn]:
        """按 turn_no 升序返回指定会话的全部轮次。"""
        stmt = (
            select(ChatTurn)
            .where(ChatTurn.thread_id == thread_id)
            .order_by(ChatTurn.turn_no.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().fetchall())

    async def get_recent_turns(
        self, thread_id: str, limit: int = 5
    ) -> list[ChatTurn]:
        """取最近 limit 轮（按 id 倒序取，再反转成时间正序），供 chat_history 使用。"""
        stmt = (
            select(ChatTurn)
            .where(ChatTurn.thread_id == thread_id)
            .order_by(ChatTurn.id.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        turns = list(result.scalars().fetchall())
        return list(reversed(turns))

    async def add_turn(
        self,
        thread_id: str,
        query: str,
        sql: Optional[str],
        result: Optional[list],
        error: Optional[str],
        clarify_json: Optional[str] = None,
    ) -> ChatTurn:
        """追加一轮，turn_no 自动递增；同时刷新 conversation.updated_at。

        result 为结果数组（list[dict]），内部序列化为 JSON 存入 result_json。

        clarify_json（session-write-contract ③）：已是序列化好的
        `{"message":..., "dropped":[...]}` 字符串，**不在本层再拼一次**——
        载荷形状由 `_persist_turn` 与 `_clarify_payload` 共同保证，
        仓储只负责存字符串。默认 None 表示这一轮没有反问。
        """
        max_turn = (
            await self.session.execute(
                select(func.coalesce(func.max(ChatTurn.turn_no), 0)).where(
                    ChatTurn.thread_id == thread_id
                )
            )
        ).scalar()

        turn = ChatTurn(
            thread_id=thread_id,
            turn_no=int(max_turn) + 1,
            query=query,
            sql_text=sql,
            result_json=json.dumps(result, ensure_ascii=False, default=str) if result is not None else None,
            error_text=error,
            clarify_json=clarify_json,
        )
        self.session.add(turn)

        # 刷新会话更新时间
        conv = await self.session.get(Conversation, thread_id)
        if conv is not None:
            conv.updated_at = datetime.now()

        await self.session.flush()
        return turn

    async def delete_conversation(self, thread_id: str):
        """删除会话：先删 chat_turn 再删 conversation（调用方负责 commit，保证同一事务）。"""
        await self.session.execute(
            delete(ChatTurn).where(ChatTurn.thread_id == thread_id)
        )
        await self.session.execute(
            delete(Conversation).where(Conversation.thread_id == thread_id)
        )
