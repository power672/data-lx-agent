"""指标信息业务实体"""

from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional


@dataclass
class MetricInfo:
    id: str
    name: Optional[str] = None
    description: Optional[str] = None
    relevant_columns: List = field(default_factory=list)
    alias: List[str] = field(default_factory=list)
    formula: Optional[str] = None
    unit: Optional[str] = None
    enabled: bool = True
    version: int = 1
    effective_from: Optional[date] = None
    visible_roles: List[str] = field(default_factory=list)
    disabled_reason: Optional[str] = None
