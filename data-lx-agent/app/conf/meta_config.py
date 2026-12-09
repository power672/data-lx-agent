"""meta_config.yaml 配置参数结构定义

用于指定待同步到元数据知识库的表格与指标信息。
与 app_config.py 不同，此结构服务于知识库同步脚本（build_meta_knowledge）。
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ColumnConfig:
    name: str
    role: str
    description: str
    alias: list[str]
    sync: bool


@dataclass
class TableConfig:
    name: str
    role: str
    description: str
    columns: list[ColumnConfig]


@dataclass
class MetricConfig:
    name: str
    description: str
    relevant_columns: list[str]
    alias: list[str]
    # B3 新增（全部可选，旧 YAML 不带这些键时走默认值）
    # effective_from 用 ISO 字符串：OmegaConf 不支持 date 类型注解（ValidationError）
    formula: Optional[str] = None
    unit: Optional[str] = None
    enabled: bool = True
    version: int = 1
    effective_from: Optional[str] = None
    visible_roles: list[str] = field(default_factory=list)
    disabled_reason: Optional[str] = None


@dataclass
class MetaConfig:
    tables: Optional[list[TableConfig]] = None
    metrics: Optional[list[MetricConfig]] = None
