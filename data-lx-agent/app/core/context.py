"""异步任务上下文变量定义

使用 ContextVar 存储当前请求的唯一标识 request_id，
在异步/多请求场景下实现上下文隔离，互不串扰。
"""

from contextvars import ContextVar

# 定义 request_id 上下文变量。
# 不设默认值（default=None），兜底逻辑在日志模块的 inject_request_id 中处理。
request_id_ctx_var: ContextVar = ContextVar("request_id", default=None)

# 定义 thread_id 上下文变量（会话标识，多轮对话持久化时进日志）。
thread_id_ctx_var: ContextVar = ContextVar("thread_id", default=None)
