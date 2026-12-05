"""table_info ORM 实体与业务实体双向转换"""

from app.models.table_info import TableInfo
from app.repositories.mysql.meta.models.table_info_mysql import TableInfoMySQL


def to_model(orm: TableInfoMySQL) -> TableInfo:
    """ORM 实体 → 业务实体"""
    return TableInfo(
        id=orm.id,
        name=orm.name,
        role=orm.role,
        description=orm.description,
        alias=orm.alias or [],
    )


def to_orm(model: TableInfo) -> TableInfoMySQL:
    """业务实体 → ORM 实体"""
    return TableInfoMySQL(
        id=model.id,
        name=model.name,
        role=model.role,
        description=model.description,
        alias=model.alias,
    )
