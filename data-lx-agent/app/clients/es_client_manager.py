"""Elasticsearch 客户端管理器

基于 elasticsearch 的 AsyncElasticsearch，封装初始化与关闭生命周期。
"""

from typing import Optional

from elasticsearch import AsyncElasticsearch

from app.conf.app_config import ESConfig


class ESClientManager:
    def __init__(self, es_config: ESConfig):
        self.es_config = es_config
        self.client: Optional[AsyncElasticsearch] = None

    def _get_url(self) -> str:
        return f"http://{self.es_config.host}:{self.es_config.port}"

    def init(self):
        self.client = AsyncElasticsearch(hosts=[self._get_url()])

    async def close(self):
        if self.client is not None:
            await self.client.close()
