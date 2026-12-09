"""chat_turn 表 ORM 实体（一问一答一轮）

对应 design.md 表结构：
  id          BIGINT AUTO_INCREMENT PRIMARY KEY
  thread_id   VARCHAR(64) NOT NULL
  turn_no     INT NOT NULL
  query       TEXT NOT NULL
  sql_text    MEDIUMTEXT NULL
  result_json MEDIUMTEXT NULL
  error_text  TEXT NULL
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
  UNIQUE KEY uk_thread_turn (thread_id, turn_no)
  KEY idx_thread (thread_id, id)
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.repositories.mysql.chat.models.base import ChatBase


class ChatTurn(ChatBase):
    __tablename__ = "chat_turn"
    __table_args__ = (
        UniqueConstraint("thread_id", "turn_no", name="uk_thread_turn"),
        Index("idx_thread", "thread_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(64), nullable=False)
    turn_no: Mapped[int] = mapped_column(Integer, nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    sql_text: Mapped[Optional[str]] = mapped_column(MEDIUMTEXT, nullable=True)
    result_json: Mapped[Optional[str]] = mapped_column(MEDIUMTEXT, nullable=True)
    error_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
