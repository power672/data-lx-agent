"""column_info 表 ORM 实体"""

from typing import Optional

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base


class ColumnInfoMySQL(Base):
    __tablename__ = "column_info"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, comment="列编号")
    name: Mapped[Optional[str]] = mapped_column(String(128), comment="列名称")
    type: Mapped[Optional[str]] = mapped_column(String(64), comment="数据类型")
    role: Mapped[Optional[str]] = mapped_column(
        String(32), comment="列角色(primary_key,foreign_key,measure,dimension)"
    )
    examples: Mapped[Optional[list]] = mapped_column(JSON, comment="数据示例")
    description: Mapped[Optional[str]] = mapped_column(Text, comment="列描述")
    alias: Mapped[Optional[list]] = mapped_column(JSON, comment="列别名")
    table_id: Mapped[Optional[str]] = mapped_column(String(64), comment="所属表编号")
