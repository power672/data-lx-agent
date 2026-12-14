"""查询接口路由（query_router）

POST /api/query：接收用户问题，返回 SSE 流式响应（约束 P1）。

M1b-3：复用已存在的 thread_id 时必须校验归属（5.5）。
新会话（owner 为哨兵 MISSING）放行，归属在首次写入时建立。
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.api.dependencies import (
    get_chat_repository,
    get_identity,
    get_query_service,
)
from app.api.routers.conversation_router import _can_access
from app.api.schemas.query_schema import QuerySchema
from app.core.audit import audit
from app.core.auth import Identity
from app.repositories.mysql.chat.chat_repository import MISSING, ChatRepository
from app.services.query_service import QueryService

query_router = APIRouter()


@query_router.post("/api/query")
async def query(
    query: QuerySchema,
    identity: Identity = Depends(get_identity),
    service: QueryService = Depends(get_query_service),
    chat_repo: ChatRepository = Depends(get_chat_repository),
):
    """智能体查询接口：流式返回执行进度与查询结果。"""
    # 5.5：续写他人会话必须先拦。在进 SSE 之前拒绝——否则客户端已开始收流，
    # 再中断只能靠 error 帧，语义不如 404 明确。
    owner = await chat_repo.get_conversation_owner(query.thread_id)
    if owner != MISSING and not _can_access(owner, identity):
        audit(
            user_id=str(identity.get("user_id") or "<anonymous>"),
            role=str(identity.get("role") or "<none>"),
            store_count=0,
            sql=None,
            outcome="rejected",
            rejected_reason="not_owner",
            thread_id=query.thread_id,
            thread_owner=owner,
        )
        raise HTTPException(status_code=404, detail="会话不存在")

    return StreamingResponse(
        service.query(query.query, query.thread_id, query.as_of, identity),
        media_type="text/event-stream",
    )
