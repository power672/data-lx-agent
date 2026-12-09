"""查询接口路由（query_router）

POST /api/query：接收用户问题，返回 SSE 流式响应（约束 P1）。
"""

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_query_service
from app.api.schemas.query_schema import QuerySchema
from app.services.query_service import QueryService

query_router = APIRouter()


@query_router.post("/api/query")
async def query(
    query: QuerySchema,
    service: QueryService = Depends(get_query_service),
):
    """智能体查询接口：流式返回执行进度与查询结果。"""
    return StreamingResponse(
        service.query(query.query, query.thread_id, query.as_of),
        media_type="text/event-stream",
    )
