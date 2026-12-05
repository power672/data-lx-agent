"""查询接口依赖项（依赖注入链，约束 P5）

通过 FastAPI 依赖注入组装 QueryService 所需的全部依赖。
关键：session 用 yield 依赖管理生命周期，保证在 SSE 流式响应
完整消费之前不会被提前 close。
"""

from typing import Optional

from fastapi import Depends
from langchain_core.language_models import BaseChatModel
from langchain_huggingface import HuggingFaceEmbeddings
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import get_llm
from app.clients import (
    chat_mysql_client_manager,
    dw_mysql_client_manager,
    embedding_client_manager,
    es_client_manager,
    meta_mysql_client_manager,
    qdrant_client_manager,
)
from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.chat.chat_repository import ChatRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.query_service import QueryService

# LLM 全局单例（ChatDeepSeek 构造开销小，复用避免每次请求重复创建）
_llm: Optional[BaseChatModel] = None


def get_llm_client() -> BaseChatModel:
    """获取 DeepSeek LLM（全局单例复用）。"""
    global _llm
    if _llm is None:
        _llm = get_llm()
    return _llm


def get_embedding_client() -> HuggingFaceEmbeddings:
    """获取本地 Embedding 客户端（惰性加载，单例）。"""
    return embedding_client_manager.get_client()


async def get_meta_session():
    """meta 库 session（yield 依赖）。

    生命周期说明：FastAPI 的 yield 依赖，其 `async with` 的清理代码
    （session close）会在「响应完成后」执行。对于 StreamingResponse，
    响应完成 = 生成器被完整消费。因此 session 在整个流式查询期间保持打开，
    不会在 generator 跑完之前被提前 close。
    """
    async with meta_mysql_client_manager.session_factory() as session:
        yield session


async def get_dw_session():
    """dw 库 session（yield 依赖，生命周期同上）。"""
    async with dw_mysql_client_manager.session_factory() as session:
        yield session


async def get_chat_session():
    """chat 库 session（yield 依赖，生命周期同上）。"""
    async with chat_mysql_client_manager.session_factory() as session:
        yield session


def get_column_qdrant_repository() -> ColumnQdrantRepository:
    return ColumnQdrantRepository(qdrant_client_manager.client)


def get_metric_qdrant_repository() -> MetricQdrantRepository:
    return MetricQdrantRepository(qdrant_client_manager.client)


def get_value_es_repository() -> ValueEsRepository:
    return ValueEsRepository(es_client_manager.client)


async def get_meta_mysql_repository(
    session: AsyncSession = Depends(get_meta_session),
) -> MetaMysqlRepository:
    return MetaMysqlRepository(session)


async def get_dw_mysql_repository(
    session: AsyncSession = Depends(get_dw_session),
) -> DWMysqlRepository:
    return DWMysqlRepository(session)


async def get_chat_repository(
    session: AsyncSession = Depends(get_chat_session),
) -> ChatRepository:
    return ChatRepository(session)


async def get_query_service(
    llm: BaseChatModel = Depends(get_llm_client),
    embedding_client: HuggingFaceEmbeddings = Depends(get_embedding_client),
    column_qdrant_repository: ColumnQdrantRepository = Depends(get_column_qdrant_repository),
    metric_qdrant_repository: MetricQdrantRepository = Depends(get_metric_qdrant_repository),
    value_es_repository: ValueEsRepository = Depends(get_value_es_repository),
    meta_mysql_repository: MetaMysqlRepository = Depends(get_meta_mysql_repository),
    dw_mysql_repository: DWMysqlRepository = Depends(get_dw_mysql_repository),
    chat_repository: ChatRepository = Depends(get_chat_repository),
) -> QueryService:
    """组装 QueryService（约束 P5：依赖注入，不在 service 内直接实例化单例）。"""
    return QueryService(
        llm=llm,
        embedding_client=embedding_client,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
        meta_mysql_repository=meta_mysql_repository,
        dw_mysql_repository=dw_mysql_repository,
        chat_repository=chat_repository,
    )
