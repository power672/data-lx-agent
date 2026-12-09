"""字段信息业务实体"""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ColumnInfo:
    id: str
    name: Optional[str] = None
    type: Optional[str] = None
    role: Optional[str] = None  # primary_key / foreign_key / measure / dimension
    examples: List = field(default_factory=list)
    description: Optional[str] = None
    alias: List[str] = field(default_factory=list)
    table_id: Optional[str] = None
