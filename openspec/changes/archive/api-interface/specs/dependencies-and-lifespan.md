# Spec: 依赖注入 + 生命周期 + 中间件（T19-T20）

## 目标

定义依赖注入链、生命周期管理、request_id 中间件的核心契约。

## 依赖注入契约（app/api/dependencies.py，约束 P5）

### session 用 yield 依赖（关键生命周期）

```python
async def get_meta_session():
    """yield 依赖：async with 的清理代码在「响应完成后」执行。
    对 StreamingResponse，响应完成 = 生成器被完整消费，
    因此 session 在整个流式查询期间保持打开，不会被提前 close。"""
    async with meta_mysql_client_manager.session_factory() as session:
        yield session
```

### llm 全局单例复用

```python
_llm: Optional[BaseChatModel] = None
def get_llm_client() -> BaseChatModel:
    global _llm
    if _llm is None:
        _llm = get_llm()
    return _llm
```

### get_query_service 依赖链

注入 llm + embedding + 6 个 repository，组装 QueryService（类型注解用 `HuggingFaceEmbeddings`，非文档的 EndpointEmbeddings）。

## 生命周期契约（app/core/lifespan.py，约束 P3）

```python
@asynccontextmanager
async def lifespan(app):
    # 启动：init 全部客户端（embedding/qdrant/es/meta_mysql/dw_mysql）
    ...
    yield
    # 关闭：close（qdrant/es/meta_mysql/dw_mysql；embedding 本地加载无 close）
```

- lifespan 仅在应用启动/关闭时执行一次，不是每请求触发。

## 中间件契约（main.py，约束 P4）

```python
@app.middleware("http")
async def add_request_id(request, call_next):
    request_id_ctx_var.set(uuid.uuid4())   # 复用 T4 的 inject_request_id 日志注入
    response = await call_next(request)
    return response
```

## CORS 契约

```python
app.add_middleware(CORSMiddleware,
    allow_origins=["*"], allow_credentials=False,
    allow_methods=["*"], allow_headers=["*"])
```
供本地浏览器 file:// 打开前端页面联调。

## 验收标准

- [ ] session yield 依赖在流式期间不提前 close
- [ ] lifespan 统一 init/close
- [ ] request_id 注入日志，并发请求隔离
- [ ] CORS 允许跨域
