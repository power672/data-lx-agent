"""chat 库 ORM 实体聚合

导入全部实体，确保 ChatBase.metadata 注册所有表（ensure_tables 依赖）。
"""

from app.repositories.mysql.chat.models.chat_turn import ChatTurn
from app.repositories.mysql.chat.models.conversation import Conversation

__all__ = [
    "Conversation",
    "ChatTurn",
]
