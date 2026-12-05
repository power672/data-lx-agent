"""查询接口请求体结构（QuerySchema）"""

from pydantic import BaseModel


class QuerySchema(BaseModel):
    """接收用户输入的查询问题与会话标识。"""

    query: str
    thread_id: str  # 会话标识（多轮对话记忆，前端用 crypto.randomUUID() 生成）
