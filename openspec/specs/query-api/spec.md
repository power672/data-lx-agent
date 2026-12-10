# 主基线契约 · 查询接口（Query API）

> 本文档是**已合并的基线契约**，所有后端接口与前端调用必须遵守。
> 变更历史：升级二新增 `thread_id` 字段（多轮对话记忆）。

## 接口定义

- **方法**：`POST /api/query`
- **响应**：`StreamingResponse`，`media_type="text/event-stream"`（遵循 `sse-protocol.md` 契约）
- **健康检查**：`GET /health` → `{"status": "ok"}`

## [L0] 鉴权契约（status: 待实现（M1））

- 请求头 `Authorization: Bearer <jwt>`；载荷含 `sub / role / org_path / cols`。
- M1 之前：缺失不拦截，仅记录 `auth: absent`；M1 起缺失 → `401`。

## 请求体契约（QuerySchema）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | `string` | 是 | 用户自然语言问题 |
| `thread_id` | `string` | 是 | 会话标识，前端 `crypto.randomUUID()` 生成，同一会话多轮共享 |
| `scope` | `string` | 否 | 调用方期望的辖域；服务端**必须校验其为身份辖域的子集**，越界即拒 [status: 待实现（M1）] |
| `as_of` | `string` | 否 | yyyyMMdd，评测用时间基准；未传用服务端时钟。L1 扩展，B3 后新增 |

请求示例：
```json
{
  "query": "华东区2025年的销售额是多少？",
  "thread_id": "3f2c1a0e-9b8d-4e5f-8a7b-6c5d4e3f2a1b"
}
```

## 多轮对话契约（thread_id）

- `thread_id` 唯一标识一个会话，后端用 LangGraph MemorySaver 按 thread_id 持久化每轮 state。
- 同一 thread_id 的多次请求共享历史（chat_history 注入，最多保留 5 轮）。
- 不同 thread_id 互不干扰。

## [L2] 跨域（仅本地调试）

`allow_origins=["*"]` **仅限本地开发**。生产必须配置白名单；
该配置不属于对外契约，不得作为部署依据。

## 生命周期契约

- FastAPI `lifespan` 启动时统一 `init()` 全部客户端（embedding/qdrant/es/meta_mysql/dw_mysql），关闭时统一 `close()`（embedding 本地加载无 close）。
- session 用 yield 依赖管理，在 SSE 生成器完整消费前不被提前 close。

## 中间件契约

- 每个请求生成唯一 `request_id`，`request_id_ctx_var.set(uuid.uuid4())`，注入日志实现并发追踪。

## 验收标准（基线）

- [ ] `POST /api/query` 返回 text/event-stream
- [ ] QuerySchema 校验 query + thread_id 非空
- [ ] thread_id 相同请求共享历史，不同互不干扰
- [ ] 本地调试允许跨域；生产必须白名单（见跨域节 [L2]）
- [ ] lifespan 统一 init/close，request_id 注入日志
