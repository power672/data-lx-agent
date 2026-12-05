# Tasks: API 接口（FastAPI + SSE）

## 任务拆分（T17 – T21）

依赖关系：

```
T17（接口层：QuerySchema + query_router + QueryService）
  ↓
T18（dependencies.py 依赖注入链）
  ↓
T19（lifespan.py 生命周期）
  ↓
T20（main.py 入口 + request_id 中间件 + 注册装配）
  ↓
T21（集成测试：启动服务 + 验证 SSE 流式）
```

---

### T17 · 接口层（QuerySchema + query_router + QueryService）

**依赖**：T1–T16（智能体已完成）

**内容**：
1. `app/api/schemas/query_schema.py`：`QuerySchema(BaseModel)`，`query: str`。
2. `app/services/query_service.py`：`QueryService` 类，`async def query(self, query: str)` 为异步生成器：
   - 组装完整 `DataAgentContext`（**含 llm**，约束 P6）
   - 完整 `DataAgentState` 初始化
   - `async for chunk in graph.astream(...)`: `yield f"data: {json.dumps(chunk, ensure_ascii=False, default=str)}\n\n"`
   - `except`: `yield f"data: {json.dumps({'error': str(e)}, ...)}\n\n"`
3. `app/api/routers/query_router.py`：`POST /api/query`，返回 `StreamingResponse(service.query(query.query), media_type="text/event-stream")`（约束 P1）。

**验收标准**：
- [ ] QuerySchema 校验 query 非空
- [ ] QueryService.query 是异步生成器，yield SSE 格式 `data: {...}\n\n`
- [ ] context 含 llm，state 全字段初始化
- [ ] 路由返回 text/event-stream

---

### T18 · dependencies.py 依赖注入链

**依赖**：T17

**内容**：
1. `app/api/dependencies.py`：
   - `get_llm_client()` → `get_llm()`
   - `get_embedding_client()` → `embedding_client_manager.get_client()`
   - `get_meta_session()` / `get_dw_session()` → yield 依赖（`async with session_factory()`）
   - `get_column_qdrant_repository()` / `get_metric_qdrant_repository()` / `get_value_es_repository()`
   - `get_meta_mysql_repository(session=Depends(get_meta_session))` / `get_dw_mysql_repository(...)`
   - `get_query_service(...)` → 组装 QueryService（约束 P5）

**验收标准**：
- [ ] session 用 yield 依赖（流式期间保持连接）
- [ ] 依赖链正确注入 llm/embedding/6 个 repository
- [ ] 类型注解用 HuggingFaceEmbeddings（非文档的 EndpointEmbeddings）

---

### T19 · lifespan.py 生命周期

**依赖**：T18

**内容**：
1. `app/core/lifespan.py`：`@asynccontextmanager` 的 `lifespan(app: FastAPI)`：
   - 启动：init 全部客户端（embedding/qdrant/es/meta_mysql/dw_mysql）
   - 关闭：close（qdrant/es/meta_mysql/dw_mysql，embedding 无 close）（约束 P3）

**验收标准**：
- [ ] 启动 init 全部客户端，关闭 close 全部
- [ ] lifespan 只执行一次
- [ ] embedding 无 close（本地加载）

---

### T20 · main.py 入口 + request_id 中间件

**依赖**：T19

**内容**：
1. 重写 `main.py`：
   - `app = FastAPI(lifespan=lifespan)`
   - `@app.middleware("http")`：`request_id_ctx_var.set(uuid.uuid4())`（约束 P4）
   - `app.include_router(query_router)`
   - 保留 `/health` 探活

**验收标准**：
- [ ] FastAPI 绑定 lifespan
- [ ] 中间件生成 request_id 注入 ContextVar
- [ ] 路由注册成功
- [ ] /health 可用

---

### T21 · 集成测试

**依赖**：T20

**内容**：
1. 启动服务（uvicorn/fastapi dev）
2. curl 或脚本请求 `POST /api/query`，验证 SSE 流式输出 stage → result 完整链路

**验收标准**：
- [ ] 服务正常启动
- [ ] SSE 响应 Content-Type 为 text/event-stream
- [ ] 流式输出包含 stage 进度序列 + 最终 result 数组
- [ ] 并发请求的 request_id 日志隔离

---

## 执行批次建议

| 批次 | 任务 |
|---|---|
| Batch 1 | T17 + T18（接口层 + 依赖注入，紧密耦合） |
| Batch 2 | T19 + T20（生命周期 + 入口装配） |
| Batch 3 | T21（集成测试） |

## DoD

- [ ] P1–P6 六条约束全部落地
- [ ] `POST /api/query` 返回 text/event-stream，数据格式 `data: {...}\n\n`
- [ ] stage / result / error 三字段严格符合前端契约
- [ ] lifespan 统一 init/close，中间件生成 request_id
- [ ] 集成测试跑通（真实 LLM + SSE 流式）
