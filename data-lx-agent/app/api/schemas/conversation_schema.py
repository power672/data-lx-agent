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


class TurnDTO(BaseModel):
    """单轮对话（一问一答）。result 从 result_json 反序列化，为数组或 null。"""

    turn_no: int
    query: str
    sql: Optional[str] = None
    result: Optional[list] = None
    error: Optional[str] = None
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
