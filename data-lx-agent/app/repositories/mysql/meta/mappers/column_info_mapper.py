"""column_info ORM 实体与业务实体双向转换"""

from app.models.column_info import ColumnInfo
from app.repositories.mysql.meta.models.column_info_mysql import ColumnInfoMySQL


def to_model(orm: ColumnInfoMySQL) -> ColumnInfo:
    """ORM 实体 → 业务实体（JSON 空值兜底为 []）"""
    return ColumnInfo(
        id=orm.id,
        name=orm.name,
        type=orm.type,
        role=orm.role,
        examples=orm.examples or [],
        description=orm.description,
        alias=orm.alias or [],
        table_id=orm.table_id,
    )


def to_orm(model: ColumnInfo) -> ColumnInfoMySQL:
    """业务实体 → ORM 实体"""
    return ColumnInfoMySQL(
        id=model.id,
        name=model.name,
        type=model.type,
        role=model.role,
        examples=model.examples,
        description=model.description,
        alias=model.alias,
        table_id=model.table_id,
    )
