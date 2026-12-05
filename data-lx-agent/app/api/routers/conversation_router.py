"""会话管理路由（conversation_router）

约束 S3：会话 REST API 全部为 JSON，不影响 /api/query 的 SSE 契约。
- GET    /api/conversations              会话列表（updated_at 倒序，默认 50）
- GET    /api/conversations/{thread_id}  单会话详情（turns 按 turn_no 升序）
- DELETE /api/conversations/{thread_id}  删除会话及其轮次
"""

import json

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_chat_repository
from app.api.schemas.conversation_schema import (
    ConversationDetail,
    ConversationSummary,
    DeleteResult,
    TurnDTO,
)
from app.repositories.mysql.chat.chat_repository import ChatRepository
from app.repositories.mysql.chat.models import Conversation

conversation_router = APIRouter()


def _to_turn_dto(turn) -> TurnDTO:
    """把 ORM 轮次转为 DTO，result_json 反序列化为数组（空则 null）。"""
    result = None
    if turn.result_json:
        result = json.loads(turn.result_json)
    return TurnDTO(
        turn_no=turn.turn_no,
        query=turn.query,
        sql=turn.sql_text,
        result=result,
        error=turn.error_text,
        created_at=turn.created_at,
    )


@conversation_router.get(
    "/api/conversations", response_model=list[ConversationSummary]
)
async def list_conversations(
    repo: ChatRepository = Depends(get_chat_repository),
):
    """会话列表（updated_at 倒序，默认 50 条）。"""
    return await repo.list_conversations()


@conversation_router.get(
    "/api/conversations/{thread_id}", response_model=ConversationDetail
)
async def get_conversation(
    thread_id: str,
    repo: ChatRepository = Depends(get_chat_repository),
):
    """单会话详情（turns 按 turn_no 升序）。"""
    conv = await repo.session.get(Conversation, thread_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    turns = await repo.get_turns(thread_id)
    return ConversationDetail(
        thread_id=thread_id,
        title=conv.title,
        turns=[_to_turn_dto(t) for t in turns],
    )


@conversation_router.delete(
    "/api/conversations/{thread_id}", response_model=DeleteResult
)
async def delete_conversation(
    thread_id: str,
    repo: ChatRepository = Depends(get_chat_repository),
):
    """删除会话及其全部轮次（物理删除 + 级联）。"""
    conv = await repo.session.get(Conversation, thread_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    await repo.delete_conversation(thread_id)
    await repo.session.commit()
    return DeleteResult(deleted=True, thread_id=thread_id)
