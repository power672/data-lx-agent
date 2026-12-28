"""灵犀知识库核心业务逻辑（MetaKnowledgeService）

编排元数据知识库构建流程：
1. 加载 meta_config.yaml 配置
2. 读取 dw 库表结构，构建 table_info / column_info 实体
3. 在单一 meta 事务中：truncate_all 清空 + 写入表/字段/指标/关联
4. 为字段与指标建立向量索引（Qdrant，幂等重建 + 分批）
5. 为维度取值建立全文索引（ES，幂等重建 + 分批）

约束遵循：
- K1 幂等：meta truncate_all / Qdrant recreate_collection / ES recreate_index
- K2 性能：get_column_values LIMIT、Embedding 分批、Qdrant/ES 分批
- K3 正确性：字段类型裁剪、确定性 ID
"""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_DNS, uuid5

from langchain_huggingface import HuggingFaceEmbeddings
from omegaconf import OmegaConf

from app.agent.dimension_map import validate_dimensions
from app.conf.meta_config import MetaConfig
from app.core.log import logger
from app.models.es.value_info_es import ValueInfoEs
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant
from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.mysql.meta.models import (
    ColumnInfoMySQL,
    ColumnMetricMySQL,
    MetricInfoMySQL,
    TableInfoMySQL,
)
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository

# Embedding 向量化批次大小（约束 K2）
EMBEDDING_BATCH_SIZE = 10


def _parse_date(v: str | None) -> date | None:
    """配置层的 ISO 日期字符串 → date；空值返回 None，格式错抛 ValueError。"""
    return date.fromisoformat(v) if v else None


def _jsonable(v):
    """把查询结果里的非 JSON 原生类型转成可序列化值（DECIMAL/日期）。"""
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


class MetaKnowledgeService:
    def __init__(
        self,
        meta_mysql_repository: MetaMysqlRepository,
        dw_mysql_repository: DWMysqlRepository,
        embedding_client: HuggingFaceEmbeddings,
        column_qdrant_repository: ColumnQdrantRepository,
        value_es_repository: ValueEsRepository,
        metric_qdrant_repository: MetricQdrantRepository,
    ):
        self.meta_mysql_repository = meta_mysql_repository
        self.dw_mysql_repository = dw_mysql_repository
        self.embedding_client = embedding_client
        self.column_qdrant_repository = column_qdrant_repository
        self.value_es_repository = value_es_repository
        self.metric_qdrant_repository = metric_qdrant_repository

    # ==================== 主流程 ====================

    async def build(self, file_path: Path):
        """构建元数据知识库主流程。"""
        # 0. 维度声明校验（最先跑：声明错了就没必要 truncate 已有数据）
        #    conf/dimension.yaml 与物理库不符即 raise，见 app/agent/dimension_map.py。
        #    刻意放在最前面：truncate_all 会清空 4 张 meta 表，
        #    若校验放在清空之后才失败，库就处在半残状态，还得重建一次。
        await validate_dimensions(self.dw_mysql_repository)

        # 1. 加载配置
        meta_config = self._load_config(file_path)
        logger.info("业务配置加载完成")

        # 2. 处理表信息
        if meta_config.tables:
            column_infos = await self._save_table_info_to_meta_db(meta_config)
            await self._save_column_info_to_qdrant(column_infos)
            await self._save_value_info_to_es(column_infos, meta_config)

        # 3. 处理指标信息
        metric_infos = await self._save_metric_info_to_meta_db(meta_config)
        await self._save_metric_info_to_qdrant(metric_infos)

        logger.info("元数据知识库构建完成")

    def _load_config(self, file_path: Path) -> MetaConfig:
        content = OmegaConf.load(file_path)
        schema = OmegaConf.structured(MetaConfig)
        return OmegaConf.to_object(OmegaConf.merge(schema, content))

    # ==================== 表信息处理 ====================

    async def _save_table_info_to_meta_db(self, meta_config: MetaConfig) -> list[ColumnInfoMySQL]:
        """读取 dw 库表结构，构建 table_info / column_info，并在单一事务中写入。

        事务边界：truncate_all（清空）+ 写入表/字段，包在同一个 begin 事务里，
        避免中途报错导致 meta 库半残状态。
        """
        table_infos: list[TableInfoMySQL] = []
        column_infos: list[ColumnInfoMySQL] = []

        logger.info("读取 dw 库字段示例值（LIMIT 100）")
        for table in meta_config.tables:
            table_infos.append(
                TableInfoMySQL(
                    id=table.name,
                    name=table.name,
                    role=table.role,
                    description=table.description,
                )
            )

            # 读取真实字段类型（inspect 反射，已裁剪为最简形式）
            column_types = await self.dw_mysql_repository.get_column_types(table.name)

            for column in table.columns:
                column_values = await self.dw_mysql_repository.get_column_values(
                    table.name, column.name
                )
                column_infos.append(
                    ColumnInfoMySQL(
                        id=f"{table.name}.{column.name}",
                        name=column.name,
                        type=column_types.get(column.name, ""),
                        role=column.role,
                        examples=[_jsonable(v) for v in column_values],
                        description=column.description,
                        alias=column.alias,
                        table_id=table.name,
                    )
                )

        # 单一事务：清空 + 写入表 + 写入字段
        async with self.meta_mysql_repository.session.begin():
            await self.meta_mysql_repository.truncate_all()
            await self.meta_mysql_repository.save_table_infos(table_infos)
            await self.meta_mysql_repository.save_column_infos(column_infos)

        logger.info("保存表信息到 meta 数据库（table_info={}, column_info={}）",
                    len(table_infos), len(column_infos))
        return column_infos

    # ==================== 字段向量索引 ====================

    @staticmethod
    def _build_embedding_text(name: str, description: str, alias: list[str]) -> str:
        """拼接字段/指标的向量化文本。

        用换行符分隔 name / description / alias，避免语义糊在一起。
        """
        parts = [name]
        if description:
            parts.append(description)
        if alias:
            parts.append(" ".join(alias))
        return "\n".join(parts)

    @staticmethod
    def _deterministic_id(prefix: str, text: str) -> str:
        """基于文本内容生成确定性 UUID（约束 K1：配合清空重建，幂等）。"""
        return str(uuid5(NAMESPACE_DNS, f"{prefix}:{text}"))

    async def _embed_in_batches(self, texts: list[str]) -> list[list[float]]:
        """分批向量化文本（约束 K2：分批，防止内存溢出/请求超时）。"""
        total_batches = (len(texts) + EMBEDDING_BATCH_SIZE - 1) // EMBEDDING_BATCH_SIZE
        logger.info("Embedding 分批向量化（batch_size={}，共 {} 批，{} 条文本）",
                    EMBEDDING_BATCH_SIZE, total_batches, len(texts))
        embeddings: list[list[float]] = []
        for i in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = texts[i : i + EMBEDDING_BATCH_SIZE]
            batch_embeddings = await self.embedding_client.aembed_documents(batch)
            embeddings.extend(batch_embeddings)
        return embeddings

    async def _save_column_info_to_qdrant(self, column_infos: list[ColumnInfoMySQL]):
        """为字段建立向量索引（幂等重建 + 确定性 ID + 分批）。"""
        # 幂等清空重建（约束 K1）
        await self.column_qdrant_repository.recreate_collection()

        ids: list[str] = []
        texts: list[str] = []
        payloads: list[ColumnInfoQdrant] = []

        for column_info in column_infos:
            text = self._build_embedding_text(
                column_info.name, column_info.description, column_info.alias
            )
            texts.append(text)
            ids.append(self._deterministic_id("column", f"{column_info.table_id}.{text}"))
            payloads.append(self._convert_column_info_to_qdrant(column_info))

        embeddings = await self._embed_in_batches(texts)
        await self.column_qdrant_repository.upsert_embedding(ids, embeddings, payloads)
        logger.info("为字段构建向量索引（{} 个向量）", len(ids))

    @staticmethod
    def _convert_column_info_to_qdrant(column_info: ColumnInfoMySQL) -> ColumnInfoQdrant:
        return ColumnInfoQdrant(
            id=column_info.id,
            name=column_info.name,
            type=column_info.type,
            role=column_info.role,
            examples=column_info.examples,
            description=column_info.description,
            alias=column_info.alias,
            table_id=column_info.table_id,
        )

    # ==================== 取值全文索引 ====================

    async def _save_value_info_to_es(self, column_infos: list[ColumnInfoMySQL], meta_config: MetaConfig):
        """为维度取值建立全文索引（幂等重建 + 唯一 ID + 分批）。"""
        # 幂等清空重建（约束 K1）
        await self.value_es_repository.recreate_index()

        # 构建字段是否同步的映射：使用 table.name.column.name 作为 key，避免跨表同名字段冲突
        column2sync: dict[str, bool] = {}
        for table in meta_config.tables:
            for column in table.columns:
                column2sync[f"{table.name}.{column.name}"] = column.sync

        value_infos: list[ValueInfoEs] = []
        for column_info in column_infos:
            sync = column2sync.get(column_info.id, False)
            if not sync:
                continue

            # 读取字段取值（LIMIT 100，约束 K2）
            column_values = await self.dw_mysql_repository.get_column_values(
                column_info.table_id, column_info.name
            )
            for column_value in column_values:
                # 唯一 ID：表名.字段名.取值（约束：防止 bulk 主键冲突覆盖）
                value_infos.append(
                    ValueInfoEs(
                        id=f"{column_info.id}.{column_value}",
                        value=str(column_value),
                        type=column_info.type,
                        column_id=column_info.id,
                        column_name=column_info.name,
                        table_id=column_info.table_id,
                        table_name=column_info.table_id,
                    )
                )

        if value_infos:
            await self.value_es_repository.upsert_values(value_infos)
        logger.info("为取值构建全文索引（{} 条）", len(value_infos))

    # ==================== 指标处理 ====================

    async def _save_metric_info_to_meta_db(self, meta_config: MetaConfig) -> list[MetricInfoMySQL]:
        """构建并写入 metric_info / column_metric（单一事务）。"""
        metric_infos: list[MetricInfoMySQL] = []
        column_metric_infos: list[ColumnMetricMySQL] = []

        if meta_config.metrics:
            for metric in meta_config.metrics:
                metric_infos.append(
                    MetricInfoMySQL(
                        id=metric.name,
                        name=metric.name,
                        description=metric.description,
                        relevant_columns=metric.relevant_columns,
                        alias=metric.alias,
                        formula=metric.formula,
                        unit=metric.unit,
                        enabled=1 if metric.enabled else 0,
                        version=metric.version,
                        effective_from=_parse_date(metric.effective_from),
                        visible_roles=(
                            ",".join(metric.visible_roles) if metric.visible_roles else None
                        ),
                        disabled_reason=metric.disabled_reason,
                    )
                )
                for relevant_column in metric.relevant_columns:
                    column_metric_infos.append(
                        ColumnMetricMySQL(
                            column_id=relevant_column,
                            metric_id=metric.name,
                        )
                    )

        # 单一事务：写入指标 + 关联（column_metric 外键依赖已满足）
        async with self.meta_mysql_repository.session.begin():
            await self.meta_mysql_repository.save_metric_infos(metric_infos)
            await self.meta_mysql_repository.save_column_metric_infos(column_metric_infos)

        logger.info("保存指标信息到 meta 数据库（metric_info={}, column_metric={}）",
                    len(metric_infos), len(column_metric_infos))
        return metric_infos

    async def _save_metric_info_to_qdrant(self, metric_infos: list[MetricInfoMySQL]):
        """为指标建立向量索引（幂等重建 + 确定性 ID + 分批）。"""
        if not metric_infos:
            return

        await self.metric_qdrant_repository.recreate_collection()

        ids: list[str] = []
        texts: list[str] = []
        payloads: list[MetricInfoQdrant] = []

        for metric_info in metric_infos:
            # 停用指标不进向量库（enabled=0 不召回；MySQL 仍留档，治理需要）
            if not metric_info.enabled:
                logger.info("跳过停用指标（不向量化）：{}", metric_info.id)
                continue
            text = self._build_embedding_text(
                metric_info.name, metric_info.description, metric_info.alias
            )
            texts.append(text)
            ids.append(self._deterministic_id("metric", text))
            payloads.append(self._convert_metric_info_to_qdrant(metric_info))

        embeddings = await self._embed_in_batches(texts)
        await self.metric_qdrant_repository.upsert_embeddings(ids, embeddings, payloads)
        logger.info("为指标构建向量索引（{} 个向量）", len(ids))

    @staticmethod
    def _convert_metric_info_to_qdrant(metric_info: MetricInfoMySQL) -> MetricInfoQdrant:
        payload = MetricInfoQdrant(
            id=metric_info.id,
            name=metric_info.name,
            description=metric_info.description,
            relevant_columns=metric_info.relevant_columns,
            alias=metric_info.alias,
        )
        # 口径直传（metric-formula-to-agent）：formula 之前只存在 MySQL，
        # 从未进 payload，于是模型看到的口径只有 description 里的散文。
        # 空值时**不写这个键**——写 `None` 会让下游拿到「有键但无值」，
        # 与「旧 payload 没这个键」两种情况行为不一致；只在有值时写，
        # 下游用 .get() 一处判空就够。
        #
        # 用 `strip()` 判空而不是 `if metric_info.formula`：纯空白（"   "）在
        # 布尔判断里为真，会被当成「有口径」写进 prompt，渲染出孤零零的
        # 「口径：   」一行——比没有更糟。配置是人手写的，空白是真会出现的值。
        formula = (metric_info.formula or "").strip()
        if formula:
            payload["formula"] = formula
        return payload
