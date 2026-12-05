"""日志管理模块

基于 Loguru 统一管理日志，支持控制台 + 文件双输出，
并通过 ContextVar 在异步/并发请求下注入 request_id，实现请求级日志追踪。
"""

import sys
from pathlib import Path

from loguru import logger

from app.conf.app_config import app_config
from app.core.context import request_id_ctx_var, thread_id_ctx_var

# 日志格式：时间 | 级别 | request_id | thread_id | 文件:函数:行号 - 消息
log_format = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "<magenta>request_id - {extra[request_id]}</magenta> | "
    "<magenta>thread - {extra[thread_id]}</magenta> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
    "<level>{message}</level>"
)


def inject_request_id(record):
    """为每条日志记录注入 request_id 与 thread_id。

    若上下文变量中未取到值，则分别兜底为 "SYSTEM" / "-"，确保日志格式化永不报错。
    """
    request_id = request_id_ctx_var.get("SYSTEM")
    record["extra"]["request_id"] = request_id
    record["extra"]["thread_id"] = thread_id_ctx_var.get("-")


# 移除 Loguru 默认控制台输出，避免重复
logger.remove()

# 打补丁，使每条日志输出前注入 request_id
logger = logger.patch(inject_request_id)

# 控制台输出
if app_config.logging.console.enable:
    logger.add(
        sink=sys.stdout,
        level=app_config.logging.console.level,
        format=log_format,
    )

# 文件输出
if app_config.logging.file.enable:
    path = Path(app_config.logging.file.path)
    path.mkdir(parents=True, exist_ok=True)
    logger.add(
        sink=path / "app.log",
        level=app_config.logging.file.level,
        format=log_format,
        rotation=app_config.logging.file.rotation,
        retention=app_config.logging.file.retention,
        encoding="utf-8",
    )
