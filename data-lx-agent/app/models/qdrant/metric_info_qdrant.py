"""Qdrant 指标向量 payload 结构"""

from typing import NotRequired, TypedDict


class MetricInfoQdrant(TypedDict):
    id: str
    name: str
    description: str
    relevant_columns: list
    alias: list
    # 结构化口径（metric-formula-to-agent）：MetricInfoMySQL.formula 的直传。
    #
    # NotRequired 不是「可选配置」，是**向后兼容的必需写法**：本键是后加的，
    # 重建前写入的旧 payload 没有它。若声明为必需，`metric_info["formula"]`
    # 在旧 payload 上会 KeyError，而读 payload 的路径（检索 → 打包 state →
    # 拼 prompt）都在请求链路上——一次忘重建知识库就会让所有问数 500。
    #
    # formula 本身在 metric_info 表里就是 nullable（`migrate_metric_info_fields.py`
    # 的 `varchar(500) NULL`），24 条里也有几条确实是空/非 SQL 文本，
    # 所以「有键无值」与「无键」都必须能走通。
    formula: NotRequired[str]
