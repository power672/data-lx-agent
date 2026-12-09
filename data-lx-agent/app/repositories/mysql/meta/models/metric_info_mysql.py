"""metric_info 表 ORM 实体"""

from datetime import date
from typing import Optional

from sqlalchemy import Date, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base


class MetricInfoMySQL(Base):
    __tablename__ = "metric_info"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, comment="指标编码")
    name: Mapped[Optional[str]] = mapped_column(String(128), comment="指标名称")
    description: Mapped[Optional[str]] = mapped_column(Text, comment="指标描述")
    relevant_columns: Mapped[Optional[list]] = mapped_column(JSON, comment="关联字段")
    alias: Mapped[Optional[list]] = mapped_column(JSON, comment="指标别名")
    formula: Mapped[Optional[str]] = mapped_column(
        String(500), comment="口径公式（可执行 SQL 片段）"
    )
    unit: Mapped[Optional[str]] = mapped_column(String(20), comment="单位：元/单/人/件/%/天")
    enabled: Mapped[int] = mapped_column(
        Integer, default=1, comment="1 启用 / 0 停用"
    )
    version: Mapped[int] = mapped_column(
        Integer, default=1, comment="口径版本，改口径 +1"
    )
    effective_from: Mapped[Optional[date]] = mapped_column(Date, comment="生效日期")
    visible_roles: Mapped[Optional[str]] = mapped_column(
        String(200), comment="可见角色，逗号分隔；NULL=全部可见"
    )
    disabled_reason: Mapped[Optional[str]] = mapped_column(
        String(200), comment="停用原因（缺什么数据）"
    )
