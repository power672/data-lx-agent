"""Elasticsearch 取值全文索引（value_info）数据访问层"""

from elasticsearch import AsyncElasticsearch

from app.models.es.value_info_es import ValueInfoEs


class ValueEsRepository:
    es_index_name = "data_agent_values"
    es_index_mappings = {
        "dynamic": False,
        "properties": {
            "id": {"type": "keyword"},
            "value": {"type": "text", "analyzer": "ik_max_word", "search_analyzer": "ik_max_word"},
            "type": {"type": "keyword"},
            "column_id": {"type": "keyword"},
            "column_name": {"type": "keyword"},
            "table_id": {"type": "keyword"},
            "table_name": {"type": "keyword"},
        },
    }

    def __init__(self, client: AsyncElasticsearch):
        self.client = client

    async def ensure_index(self):
        """确保取值索引存在，不存在则创建。"""
        if not await self.client.indices.exists(index=self.es_index_name):
            await self.client.indices.create(
                index=self.es_index_name, mappings=self.es_index_mappings
            )

    async def recreate_index(self):
        """删除并重建索引（约束 K1 幂等：清空重建，避免重复脏数据）。"""
        if await self.client.indices.exists(index=self.es_index_name):
            await self.client.indices.delete(index=self.es_index_name)
        await self.client.indices.create(
            index=self.es_index_name, mappings=self.es_index_mappings
        )

    async def upsert_values(self, value_infos: list[ValueInfoEs], batch_size: int = 20):
        """分批写入取值文档建立全文索引（约束 K2：分批 bulk）。

        使用 ValueInfoEs.id 作为 ES 文档 _id，保证同一条取值重复写入时幂等覆盖，
        而非产生重复文档。
        """
        for i in range(0, len(value_infos), batch_size):
            operations = []
            batch_value_infos = value_infos[i : i + batch_size]
            for batch_value_info in batch_value_infos:
                operations.append(
                    {"index": {"_index": self.es_index_name, "_id": batch_value_info["id"]}}
                )
                operations.append(batch_value_info)
            await self.client.bulk(operations=operations)

    async def search(
        self, keyword: str, threshold: float = 0.6, limit: int = 5
    ) -> list[ValueInfoEs]:
        """全文检索召回字段取值（供 agent recall_value 节点调用）。

        match 查询 + min_score 阈值过滤。
        """
        result = await self.client.search(
            index=self.es_index_name,
            query={"match": {"value": keyword}},
            min_score=threshold,
            size=limit,
        )
        return [hit["_source"] for hit in result["hits"]["hits"]]
