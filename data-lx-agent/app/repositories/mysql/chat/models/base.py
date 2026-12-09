"""chat 库独立的 SQLAlchemy 声明式基类

约束 S1：会话数据独立成 chat 库，不得复用 meta 的 Base，
避免 create_all 时把会话表建到 meta 库或与元数据表混淆。
"""

from sqlalchemy.orm import DeclarativeBase


class ChatBase(DeclarativeBase):
    pass
