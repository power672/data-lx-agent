"""FastAPI 生命周期管理（约束 P3）

应用启动时统一初始化全部客户端，关闭时统一释放。
lifespan 仅在应用启动/关闭时执行一次，不是每个请求都触发。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.clients import (
    chat_mysql_client_manager,
    dw_mysql_client_manager,
    embedding_client_manager,
    es_client_manager,
    meta_mysql_client_manager,
    qdrant_client_manager,
)
from app.core.log import logger
from app.repositories.mysql.chat import ChatRepository


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ===== 应用启动：初始化客户端 =====
    logger.info("FastAPI 应用启动，初始化客户端...")
    embedding_client_manager.init()
    qdrant_client_manager.init()
    es_client_manager.init()
    meta_mysql_client_manager.init()
    dw_mysql_client_manager.init()
    chat_mysql_client_manager.init()
    # 会话表幂等建表（chat 库独立于 meta/dw）
    async with chat_mysql_client_manager.session_factory() as session:
        await ChatRepository(session).ensure_tables()
    logger.info("客户端初始化完成")

    yield  # 应用运行阶段

    # ===== 应用关闭：释放资源 =====
    logger.info("FastAPI 应用关闭，释放客户端资源...")
    await qdrant_client_manager.close()
    await es_client_manager.close()
    await meta_mysql_client_manager.close()
    await dw_mysql_client_manager.close()
    await chat_mysql_client_manager.close()
    # 注意：embedding 为本地模型加载，无 close 方法
    logger.info("客户端资源释放完成")
