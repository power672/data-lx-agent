"""表信息业务实体"""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class TableInfo:
    id: str
    name: Optional[str] = None
    role: Optional[str] = None
    description: Optional[str] = None
    alias: List[str] = field(default_factory=list)
