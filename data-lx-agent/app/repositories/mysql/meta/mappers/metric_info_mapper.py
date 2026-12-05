"""metric_info ORM 实体与业务实体双向转换"""

from app.models.metric_info import MetricInfo
from app.repositories.mysql.meta.models.metric_info_mysql import MetricInfoMySQL


def to_model(orm: MetricInfoMySQL) -> MetricInfo:
    """ORM 实体 → 业务实体（JSON 空值兜底为 []）"""
    return MetricInfo(
        id=orm.id,
        name=orm.name,
        description=orm.description,
        relevant_columns=orm.relevant_columns or [],
        alias=orm.alias or [],
    )


def to_orm(model: MetricInfo) -> MetricInfoMySQL:
    """业务实体 → ORM 实体"""
    return MetricInfoMySQL(
        id=model.id,
        name=model.name,
        description=model.description,
        relevant_columns=model.relevant_columns,
        alias=model.alias,
    )
