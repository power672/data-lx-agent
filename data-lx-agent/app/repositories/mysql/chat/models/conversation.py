"""conversation 表 ORM 实体（会话主表）

对应 design.md 表结构：
  thread_id         VARCHAR(64) PRIMARY KEY
  title             VARCHAR(100) NOT NULL DEFAULT ''
  owner_id          VARCHAR(64) NULL
  org_path_snapshot VARCHAR(200) NULL
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
  updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
  KEY idx_updated (updated_at)
  KEY idx_owner (owner_id)

本文件的表结构描述与 ``scripts/migrate_add_owner.py`` 必须保持一致：
仓库内没有独立的 DDL 文件，改表只能通过该迁移脚本，且两侧需同步修改。
"""

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.repositories.mysql.chat.models.base import ChatBase


class Conversation(ChatBase):
    __tablename__ = "conversation"

    thread_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    # 归属用户；NULL 表示无主（历史数据与测试产物），仅 hq 角色可见
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # 创建时的辖域快照，用于审计；NULL 表示未记录（加列前的历史数据）
    org_path_snapshot: Mapped[str | None] = mapped_column(String(200), nullable=True)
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
