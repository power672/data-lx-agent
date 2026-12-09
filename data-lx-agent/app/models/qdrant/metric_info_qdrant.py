"""Qdrant 指标向量 payload 结构"""

from typing import TypedDict


class MetricInfoQdrant(TypedDict):
    id: str
    name: str
    description: str
    relevant_columns: list
    alias: list
