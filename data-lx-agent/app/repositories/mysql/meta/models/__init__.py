"""元数据 ORM 实体聚合

导入全部实体，确保 Base.metadata 注册所有表（create_all 依赖）。
"""

from app.repositories.mysql.meta.models.column_info_mysql import ColumnInfoMySQL
from app.repositories.mysql.meta.models.column_metric_mysql import ColumnMetricMySQL
from app.repositories.mysql.meta.models.metric_info_mysql import MetricInfoMySQL
from app.repositories.mysql.meta.models.table_info_mysql import TableInfoMySQL

__all__ = [
    "TableInfoMySQL",
    "ColumnInfoMySQL",
    "MetricInfoMySQL",
    "ColumnMetricMySQL",
]
