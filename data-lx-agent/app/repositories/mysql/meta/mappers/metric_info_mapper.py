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
        formula=orm.formula,
        unit=orm.unit,
        enabled=True if orm.enabled is None else bool(orm.enabled),
        version=1 if orm.version is None else orm.version,
        effective_from=orm.effective_from,
        visible_roles=[r.strip() for r in (orm.visible_roles or "").split(",") if r.strip()],
        disabled_reason=orm.disabled_reason,
    )


def to_orm(model: MetricInfo) -> MetricInfoMySQL:
    """业务实体 → ORM 实体"""
    return MetricInfoMySQL(
        id=model.id,
        name=model.name,
        description=model.description,
        relevant_columns=model.relevant_columns,
        alias=model.alias,
        formula=model.formula,
        unit=model.unit,
        enabled=1 if model.enabled else 0,
        version=model.version,
        effective_from=model.effective_from,
        visible_roles=",".join(model.visible_roles) if model.visible_roles else None,
        disabled_reason=model.disabled_reason,
    )
