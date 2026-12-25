"""会话管理路由（conversation_router）

约束 S3：会话 REST API 全部为 JSON，不影响 /api/query 的 SSE 契约。
- GET    /api/conversations              会话列表（updated_at 倒序，默认 50）
- GET    /api/conversations/{thread_id}  单会话详情（turns 按 turn_no 升序）
- DELETE /api/conversations/{thread_id}  删除会话及其轮次

M1b-3：三个接口都要求身份，并按 owner_id 做归属校验。
越权一律 404（不用 403）——403 等于承认「这个会话存在」，可用于枚举。
"""

import json

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_chat_repository, get_identity
from app.api.schemas.conversation_schema import (
    ConversationDetail,
    ConversationSummary,
    DeleteResult,
    TurnDTO,
)
from app.core.audit import audit
from app.core.auth import Identity
from app.repositories.mysql.chat.chat_repository import ChatRepository
from app.repositories.mysql.chat.models import Conversation

conversation_router = APIRouter()


def _can_access(owner_id: str | None, identity: Identity) -> bool:
    """归属判定。None 表示无主，仅 hq 可访问。"""
    if identity["role"] == "hq":
        return True
    if owner_id is None:
        return False
    return owner_id == identity["user_id"]


def _not_found() -> HTTPException:
    """统一的 404：文案不透露会话是否存在，也不区分「无主」与「他人」。"""
    return HTTPException(status_code=404, detail="会话不存在")


def _audit_not_owner(identity: Identity, thread_id: str, owner_id: str | None) -> None:
    """归属拒绝的审计（8.2）。旁路，绝不因审计失败影响响应。"""
    audit(
        user_id=str(identity.get("user_id") or "<anonymous>"),
        role=str(identity.get("role") or "<none>"),
        store_count=0,
        sql=None,
        outcome="rejected",
        rejected_reason="not_owner",
        thread_id=thread_id,
        thread_owner=owner_id,
    )


def _to_turn_dto(turn) -> TurnDTO:
    """把 ORM 轮次转为 DTO，result_json / clarify_json 反序列化（空则 null）。

    clarify_json（session-write-contract ③）：存的就是 SSE clarify 帧的载荷
    `{"message": ..., "dropped": [...]}`，这里原样反序列化后交给前端还原提示条。
    历史行（迁移前写入）本列为 NULL → clarify=None，前端沿用「只有进度条」的
    老行为——**不回填**，见 `models/chat_turn.py` 的说明。
    """
    result = None
    if turn.result_json:
        result = json.loads(turn.result_json)
    clarify = None
    if getattr(turn, "clarify_json", None):
        # 只取 message / dropped 两项：多出来的键（未来若要扩载荷）不应
        # 直接透给前端，也不应因为多了键就让整个 TurnDTO 校验失败。
        raw = json.loads(turn.clarify_json)
        clarify = {"message": raw.get("message", ""), "dropped": raw.get("dropped") or []}
    return TurnDTO(
        turn_no=turn.turn_no,
        query=turn.query,
        sql=turn.sql_text,
        result=result,
        error=turn.error_text,
        clarify=clarify,
        created_at=turn.created_at,
    )


@conversation_router.get(
    "/api/conversations", response_model=list[ConversationSummary]
)
async def list_conversations(
    repo: ChatRepository = Depends(get_chat_repository),
    identity: Identity = Depends(get_identity),
):
    """会话列表（updated_at 倒序，默认 50 条）。

    hq 传 owner_id=None（不过滤，看全部）；其他角色只看自己。
    """
    owner = None if identity["role"] == "hq" else identity["user_id"]
    return await repo.list_conversations(owner_id=owner)


@conversation_router.get(
    "/api/conversations/{thread_id}", response_model=ConversationDetail
)
async def get_conversation(
    thread_id: str,
    repo: ChatRepository = Depends(get_chat_repository),
    identity: Identity = Depends(get_identity),
):
    """单会话详情（turns 按 turn_no 升序）。"""
    conv = await repo.session.get(Conversation, thread_id)
    if conv is None:
        raise _not_found()
    if not _can_access(conv.owner_id, identity):
        _audit_not_owner(identity, thread_id, conv.owner_id)
        raise _not_found()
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
    identity: Identity = Depends(get_identity),
):
    """删除会话及其全部轮次（物理删除 + 级联）。"""
    conv = await repo.session.get(Conversation, thread_id)
    if conv is None:
        raise _not_found()
    if not _can_access(conv.owner_id, identity):
        _audit_not_owner(identity, thread_id, conv.owner_id)
        raise _not_found()
    await repo.delete_conversation(thread_id)
    await repo.session.commit()
    return DeleteResult(deleted=True, thread_id=thread_id)
