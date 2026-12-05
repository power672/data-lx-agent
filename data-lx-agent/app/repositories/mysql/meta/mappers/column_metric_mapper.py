"""column_metric ORM 实体与业务实体双向转换（联合主键）"""

from app.models.column_metric import ColumnMetric
from app.repositories.mysql.meta.models.column_metric_mysql import ColumnMetricMySQL


def to_model(orm: ColumnMetricMySQL) -> ColumnMetric:
    """ORM 实体 → 业务实体"""
    return ColumnMetric(column_id=orm.column_id, metric_id=orm.metric_id)


def to_orm(model: ColumnMetric) -> ColumnMetricMySQL:
    """业务实体 → ORM 实体"""
    return ColumnMetricMySQL(column_id=model.column_id, metric_id=model.metric_id)
