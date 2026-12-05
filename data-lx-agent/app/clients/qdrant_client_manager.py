"""Qdrant 客户端管理器

基于 qdrant-client 的 AsyncQdrantClient，管理向量集合的连接与基础操作。
"""

from typing import Optional

from qdrant_client import AsyncQdrantClient

from app.conf.app_config import QdrantConfig


class QdrantClientManager:
    def __init__(self, qdrant_config: QdrantConfig):
        self.qdrant_config = qdrant_config
        self.client: Optional[AsyncQdrantClient] = None

    def _get_url(self) -> str:
        return f"http://{self.qdrant_config.host}:{self.qdrant_config.port}"

    def init(self):
        # check_compatibility=False：跳过客户端与服务端版本兼容性检查，
        # 消除 "client version is incompatible with server version" 警告。
        self.client = AsyncQdrantClient(self._get_url(), check_compatibility=False)

    async def close(self):
        if self.client is not None:
            await self.client.close()
