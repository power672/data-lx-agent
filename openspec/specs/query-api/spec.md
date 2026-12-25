# 主基线契约 · 查询接口（Query API）

> 本文档是**已合并的基线契约**，所有后端接口与前端调用必须遵守。
> 变更历史：升级二新增 `thread_id` 字段（多轮对话记忆）。

## Purpose
查询接口 SHALL 以 SSE 流式返回生成与执行结果，
并用统一请求体、会话标识与鉴权头约束每一次调用。

## Requirements

### Requirement: 接口定义
接口定义 SHALL 提供 `POST /api/query` 以 `text/event-stream` 流式返回，并提供 `GET /health` 健康检查。

- **方法**：`POST /api/query`
- **响应**：`StreamingResponse`，`media_type="text/event-stream"`（遵循 `sse-protocol.md` 契约）
- **健康检查**：`GET /health` → `{"status": "ok"}`

#### Scenario: 流式响应
- **WHEN** 调用 `POST /api/query`
- **THEN** 返回 `media_type="text/event-stream"` 的流式响应

#### Scenario: 健康检查
- **WHEN** 调用 `GET /health`
- **THEN** 返回 `{"status": "ok"}`

### Requirement: 鉴权契约 [L0]
服务端 SHALL 从 `Authorization: Bearer <jwt>` 解出 `sub` / `role` / `org_path` / `cols`，
缺失或非法时返回 401；`scope` 字段若提供，必须是身份辖域的子集。

#### Scenario: 正常 token
- **WHEN** 请求带有效 JWT
- **THEN** 解出身份并写入请求上下文，供后续节点使用

#### Scenario: 缺失凭据被拒
- **WHEN** 请求头缺失 `Authorization`
- **THEN** 返回 401，不返回任何业务数据

#### Scenario: scope 越界即拒
- **WHEN** 请求体 `scope` 不是身份辖域的子集
- **THEN** 拒绝请求并返回可读原因

### Requirement: 请求体契约（QuerySchema）
请求体 SHALL 按 QuerySchema 校验：`query` 与 `thread_id` 必填，`scope` 必须是身份辖域的子集。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | `string` | 是 | 用户自然语言问题 |
| `thread_id` | `string` | 是 | 会话标识，前端 `crypto.randomUUID()` 生成，同一会话多轮共享 |
| `scope` | `string` | 否 | 调用方期望的辖域；服务端**必须校验其为身份辖域的子集**，越界即拒 |
| `as_of` | `string` | 否 | yyyyMMdd，评测用时间基准；未传用服务端时钟。L1 扩展，B3 后新增 |

请求示例：
```json
{
  "query": "华东区2025年的销售额是多少？",
  "thread_id": "3f2c1a0e-9b8d-4e5f-8a7b-6c5d4e3f2a1b"
}
```

#### Scenario: 必填项缺失
- **WHEN** 请求体缺 `query` 或 `thread_id`
- **THEN** 校验失败，请求不被受理

#### Scenario: scope 越界
- **WHEN** 传入的 `scope` 超出调用者身份辖域
- **THEN** 拒绝该请求，不放行越界范围

### Requirement: 多轮对话契约（thread_id）
多轮对话 SHALL 按 `thread_id` 隔离，同一 id 共享历史、不同 id 互不干扰。

- `thread_id` 唯一标识一个会话，图运行时 state 由 LangGraph MemorySaver 按 thread_id 保存（进程内、不落库）。
- **`chat_history` 的唯一来源是 MySQL `chat` 库的最近 5 轮**（见 `conversation-storage` 的读取契约），不再从 `graph.aget_state` 捞取。
- 同一 thread_id 的多次请求共享历史（chat_history 注入，最多保留 5 轮）。
- 不同 thread_id 互不干扰。

#### Scenario: 同 id 共享历史
- **WHEN** 同一 `thread_id` 连续发起多次请求
- **THEN** 共享 chat_history，最多保留 5 轮

#### Scenario: 不同 id 隔离
- **WHEN** 两个不同 `thread_id` 的并发请求
- **THEN** 各自 state 与历史互不干扰

#### Scenario: 历史不依赖进程内 checkpoint
- **GIVEN** 服务重启，MemorySaver 中的 state 已丢失
- **WHEN** 同一 `thread_id` 再发一轮请求
- **THEN** 仍能从 MySQL `chat` 库读出最近 5 轮历史，多轮行为不变

### Requirement: 跨域（仅本地调试） [L2]
跨域 SHALL 仅在本地开发放开 `allow_origins=["*"]`，生产必须配置白名单。

`allow_origins=["*"]` **仅限本地开发**。生产必须配置白名单；
该配置不属于对外契约，不得作为部署依据。

#### Scenario: 生产用通配跨域
- **WHEN** 以 `allow_origins=["*"]` 部署到生产
- **THEN** 视为违规配置，必须改为白名单

### Requirement: 生命周期契约
生命周期 SHALL 在 `lifespan` 启动时统一 `init()` 全部客户端，关闭时统一 `close()`，
并在 SSE 生成器完整消费前不提前 close session。

- FastAPI `lifespan` 启动时统一 `init()` 全部客户端（embedding/qdrant/es/meta_mysql/dw_mysql），关闭时统一 `close()`（embedding 本地加载无 close）。
- session 用 yield 依赖管理，在 SSE 生成器完整消费前不被提前 close。

#### Scenario: 启动统一初始化
- **WHEN** 应用启动
- **THEN** embedding / qdrant / es / meta_mysql / dw_mysql 均完成 `init()`

#### Scenario: SSE 未消费完不关闭
- **WHEN** SSE 生成器仍在推送
- **THEN** session 不被提前 `close()`

### Requirement: 中间件契约
中间件 SHALL 为每个请求生成唯一 `request_id` 并注入日志，用于并发追踪。

- 每个请求生成唯一 `request_id`，`request_id_ctx_var.set(uuid.uuid4())`，注入日志实现并发追踪。

#### Scenario: 单请求单 id
- **WHEN** 一次请求进入
- **THEN** 该请求全链路日志带同一个 `request_id`，与其它请求不重复

### Requirement: 验收标准（基线）
验收标准 SHALL 由下列 5 条构成。

- [ ] `POST /api/query` 返回 text/event-stream
- [ ] QuerySchema 校验 query + thread_id 非空
- [ ] thread_id 相同请求共享历史，不同互不干扰
- [ ] 本地调试允许跨域；生产必须白名单（见跨域节 [L2]）
- [ ] lifespan 统一 init/close，request_id 注入日志

#### Scenario: 五项逐条可验
- **WHEN** 执行基线验收
- **THEN** 上列 5 条逐条可复现，缺一条即未达标
