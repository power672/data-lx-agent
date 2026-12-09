"""table_info 表 ORM 实体"""

from typing import Optional

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base


class TableInfoMySQL(Base):
    __tablename__ = "table_info"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, comment="表编号")
    name: Mapped[Optional[str]] = mapped_column(String(128), comment="表名称")
    role: Mapped[Optional[str]] = mapped_column(String(32), comment="表类型(fact/dim)")
    description: Mapped[Optional[str]] = mapped_column(Text, comment="表描述")
    alias: Mapped[Optional[list]] = mapped_column(JSON, comment="表别名")
