"""字段取值业务实体（供 ES 全文检索）"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class ValueInfo:
    column_id: str
    value: Optional[str] = None
