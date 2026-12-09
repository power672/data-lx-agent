"""conversation 表 ORM 实体（会话主表）

对应 design.md 表结构：
  thread_id  VARCHAR(64) PRIMARY KEY
  title      VARCHAR(100) NOT NULL DEFAULT ''
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
  KEY idx_updated (updated_at)
"""

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.repositories.mysql.chat.models.base import ChatBase


class Conversation(ChatBase):
    __tablename__ = "conversation"

    thread_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        index=True,
    )
