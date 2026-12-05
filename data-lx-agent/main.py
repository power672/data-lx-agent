# 数仓灵犀 - FastAPI 服务入口

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers.conversation_router import conversation_router
from app.api.routers.query_router import query_router
from app.core.context import request_id_ctx_var
from app.core.lifespan import lifespan

# 创建 FastAPI 应用，绑定生命周期（约束 P3）
app = FastAPI(
    title="数仓灵犀",
    description="NL2SQL + RAG 智能数据问答系统",
    lifespan=lifespan,
)

# 跨域配置：允许所有来源访问，供本地浏览器直接打开 test_client.html 联调
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """中间件：为每个请求生成唯一 request_id，注入 ContextVar（约束 P4）。

    复用 T4 实现的 inject_request_id 日志注入，实现并发请求的日志追踪。
    """
    request_id_ctx_var.set(uuid.uuid4())
    response = await call_next(request)
    return response


# 注册查询路由
app.include_router(query_router)

# 注册会话管理路由
app.include_router(conversation_router)


@app.get("/health")
async def health():
    """健康检查探活接口。"""
    return {"status": "ok"}
