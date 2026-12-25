"""会话接口响应结构（conversation）"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ConversationSummary(BaseModel):
    """会话列表项。"""

    thread_id: str
    title: str
    turn_count: int
    updated_at: datetime


class ClarifyPayload(BaseModel):
    """反问载荷（session-write-contract ③）。

    与 SSE clarify 帧的 `clarify` 字段逐字一致：`{"message": ..., "dropped": [...]}`。
    刷新历史时前端用它把提示条还原回来。
    """

    message: str
    dropped: list[str] = []


class TurnDTO(BaseModel):
    """单轮对话（一问一答）。result 从 result_json 反序列化，为数组或 null。

    clarify（session-write-contract ③）：反问那一轮记下的提问载荷；
    非反问轮与**历史行**（迁移前的旧数据）均为 None。
    """

    turn_no: int
    query: str
    sql: Optional[str] = None
    result: Optional[list] = None
    error: Optional[str] = None
    clarify: Optional[ClarifyPayload] = None
    created_at: datetime


class ConversationDetail(BaseModel):
    """单会话详情（turns 按 turn_no 升序）。"""

    thread_id: str
    title: str
    turns: list[TurnDTO]


class DeleteResult(BaseModel):
    """删除结果。"""

    deleted: bool
    thread_id: str
