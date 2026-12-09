"""字段-指标关联业务实体

采用联合主键 (column_id, metric_id)，无独立 id 字段。
"""

from dataclasses import dataclass


@dataclass
class ColumnMetric:
    column_id: str
    metric_id: str
