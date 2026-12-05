# Spec: 查询接口核心契约（QuerySchema + QueryService）

## 目标

定义查询接口的请求体结构与流式响应核心契约（对应 T17-T18）。

## 数据结构定义

### QuerySchema（app/api/schemas/query_schema.py）

```python
class QuerySchema(BaseModel):
    query: str        # 用户自然语言问题
    thread_id: str    # 会话标识（多轮记忆，前端 crypto.randomUUID() 生成）
```

### QueryService 构造参数（依赖注入，约束 P5）

```python
QueryService(
    llm,                          # BaseChatModel（DeepSeek）
    embedding_client,             # HuggingFaceEmbeddings（本地 BGE）
    column_qdrant_repository,     # 字段向量库
    metric_qdrant_repository,     # 指标向量库
    value_es_repository,          # 取值全文索引
    meta_mysql_repository,        # 元数据库
    dw_mysql_repository,          # 数仓（只读）
)
```

## 核心契约

### 1. SSE 序列化（约束 P1）

```python
def _sse_data(obj) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False, default=str)}\n\n"
```
- `ensure_ascii=False`：保留中文不转义
- `default=str`：兜底 datetime 等不可序列化类型

### 2. 异常兜底（约束 P1/P2，极重要）

```python
except Exception as e:
    logger.error(...)
    yield _sse_data({"error": str(e)})   # 绝不让 FastAPI 抛 500 断开连接
```

### 3. 心跳机制

```python
chunk = await asyncio.wait_for(stream.__anext__(), timeout=30)
# TimeoutError → yield ": ping\n\n"（SSE 注释行，保活）
```

### 4. 多轮记忆（升级二，已并入基线）

- `_load_chat_history(config)`：`graph.aget_state` 捞上轮 query+sql，累积 chat_history（保留 5 轮）
- `astream(config={"configurable": {"thread_id": thread_id}})`

## 验收标准

- [ ] QueryService.query 是异步生成器，yield `data: {...}\n\n`
- [ ] 异常兜底返回 error，不抛 500
- [ ] 心跳超时 30s 发送 `: ping`
- [ ] thread_id 相同请求共享历史
