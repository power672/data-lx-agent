"""MySQL 客户端管理器

基于 SQLAlchemy 异步引擎（asyncmy 驱动），管理 meta 与 dw 两个库的
引擎与会话工厂。异步铁律：autoflush=False、expire_on_commit=False。
"""

from typing import Optional, Union

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)

from app.conf.app_config import DBConfig


class MysqlClientManager:
    def __init__(self, db_config: DBConfig):
        self.db_config = db_config
        self.engine: Optional[AsyncEngine] = None
        self.session_factory: Optional[async_sessionmaker] = None

    def _get_url(self) -> str:
        return (
            f"mysql+asyncmy://{self.db_config.user}:{self.db_config.password}"
            f"@{self.db_config.host}:{self.db_config.port}/{self.db_config.database}"
            f"?charset=utf8mb4"
        )

    def init(self):
        """创建异步引擎与会话工厂。"""
        self.engine = create_async_engine(
            self._get_url(),
            pool_size=10,
            pool_pre_ping=True,
        )
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    async def close(self):
        if self.engine is not None:
            await self.engine.dispose()
