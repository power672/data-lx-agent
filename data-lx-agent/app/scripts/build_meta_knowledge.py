"""元数据知识库同步脚本入口

用法：
    python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml

流程：
    1. 解析 -c/--conf 参数获取配置文件路径
    2. 初始化各客户端管理器（MySQL/Qdrant/ES/Embedding）
    3. 组装 repository + service，调用 MetaKnowledgeService.build()
    4. 释放资源
"""

import argparse
import asyncio
from pathlib import Path

from app.clients import (
    dw_mysql_client_manager,
    embedding_client_manager,
    es_client_manager,
    meta_mysql_client_manager,
    qdrant_client_manager,
)
from app.core.log import logger
from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.meta_knowledge_service import MetaKnowledgeService


async def build(config_path: Path):
    # 1. 初始化客户端
    meta_mysql_client_manager.init()
    dw_mysql_client_manager.init()
    qdrant_client_manager.init()
    es_client_manager.init()

    # 2. 组装 repository（持有各自的 session / client）
    async with (
        meta_mysql_client_manager.session_factory() as meta_session,
        dw_mysql_client_manager.session_factory() as dw_session,
    ):
        meta_mysql_repository = MetaMysqlRepository(meta_session)
        dw_mysql_repository = DWMysqlRepository(dw_session)
        embedding_client = embedding_client_manager.get_client()
        column_qdrant_repository = ColumnQdrantRepository(qdrant_client_manager.client)
        value_es_repository = ValueEsRepository(es_client_manager.client)
        metric_qdrant_repository = MetricQdrantRepository(qdrant_client_manager.client)

        # 3. 组装 service 并执行
        service = MetaKnowledgeService(
            meta_mysql_repository=meta_mysql_repository,
            dw_mysql_repository=dw_mysql_repository,
            embedding_client=embedding_client,
            column_qdrant_repository=column_qdrant_repository,
            value_es_repository=value_es_repository,
            metric_qdrant_repository=metric_qdrant_repository,
        )
        await service.build(config_path)

    # 4. 释放资源
    await meta_mysql_client_manager.close()
    await dw_mysql_client_manager.close()
    await qdrant_client_manager.close()
    await es_client_manager.close()


def main():
    parser = argparse.ArgumentParser(
        prog="build_meta_knowledge",
        description="构建数仓灵犀元数据知识库（meta 库 + Qdrant + ES）",
    )
    parser.add_argument(
        "-c",
        "--conf",
        required=True,
        help="meta_config.yaml 配置文件路径，如 conf/meta_config.yaml",
    )
    args = parser.parse_args()

    config_path = Path(args.conf)
    if not config_path.exists():
        logger.error("配置文件不存在：{}", config_path.resolve())
        raise SystemExit(1)

    logger.info("开始构建元数据知识库，配置：{}", config_path.resolve())
    asyncio.run(build(config_path))
    logger.info("元数据知识库构建完成")


if __name__ == "__main__":
    main()
