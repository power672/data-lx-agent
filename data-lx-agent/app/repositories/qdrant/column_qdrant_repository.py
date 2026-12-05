"""Qdrant 字段向量集合（column_info）数据访问层"""

from typing import Optional

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.models import Distance, PointStruct, VectorParams

from app.conf.app_config import app_config
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant


class ColumnQdrantRepository:
    collection_name = "data-lx-agent-column"

    def __init__(self, client: AsyncQdrantClient):
        self.client = client

    async def ensure_collection(self):
        """确保字段向量集合存在，不存在则创建。"""
        if not await self.client.collection_exists(self.collection_name):
            await self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=app_config.qdrant.embedding_size, distance=Distance.COSINE
                ),
            )

    async def recreate_collection(self):
        """清空并重建集合（约束 K1 幂等：清空重建，避免重复脏数据）。"""
        if await self.client.collection_exists(self.collection_name):
            await self.client.delete_collection(self.collection_name)
        await self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(
                size=app_config.qdrant.embedding_size, distance=Distance.COSINE
            ),
        )

    async def upsert_embedding(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        payloads: list[ColumnInfoQdrant],
        batch_size: int = 10,
    ):
        """分批保存字段向量到 Qdrant（约束 K2：分批，防止一次性请求过大）。"""
        zipped = list(zip(ids, embeddings, payloads))
        for i in range(0, len(zipped), batch_size):
            batch = zipped[i : i + batch_size]
            points = [
                PointStruct(id=id, vector=embedding, payload=payload)
                for id, embedding, payload in batch
            ]
            await self.client.upsert(
                collection_name=self.collection_name, points=points
            )

    async def search(
        self, embedding: list[float], score_threshold: float = 0.6, limit: int = 5
    ) -> list[ColumnInfoQdrant]:
        """向量检索召回字段信息（供 agent recall_column 节点调用）。"""
        results = await self.client.query_points(
            collection_name=self.collection_name,
            query=embedding,
            score_threshold=score_threshold,
            limit=limit,
        )
        return [point.payload for point in results.points]
