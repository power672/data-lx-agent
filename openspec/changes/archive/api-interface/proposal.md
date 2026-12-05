# Proposal: API 接口（FastAPI + SSE）

## Why

智能体工作流（第 6 章）已完成并通过 E2E 验证。本阶段把它封装为对外可调用的 HTTP 流式接口，让前端通过 SSE 实时接收执行进度（stage）与查询结果（result）。

## What

实现一个 FastAPI 查询接口 `POST /api/query`，接收用户问题，流式返回智能体执行过程。

| 层 | 交付物 |
|---|---|
| 请求体 | `query_schema.py`（QuerySchema: query: str） |
| 路由 | `query_router.py`（POST /api/query，SSE 流式响应） |
| 业务 | `query_service.py`（组装 context + 调 graph.astream + SSE 序列化） |
| 依赖注入 | `dependencies.py`（get_query_service 依赖链） |
| 生命周期 | `lifespan.py`（统一 init/close 客户端） |
| 入口 + 中间件 | `main.py`（FastAPI 入口 + request_id 中间件 + 注册路由/lifespan） |

## 底层约束（本阶段铁律）

### 🔒 约束 P1 · SSE 协议格式

- 响应 `media_type="text/event-stream"`（MIME 类型，告知客户端按 SSE 解析）
- 每条消息严格 `data: {json}\n\n`（**末尾两个换行符**，SSE 消息边界）
- 序列化用 `json.dumps(obj, ensure_ascii=False, default=str)`：`ensure_ascii=False` 保留中文，`default=str` 兜底 datetime 等不可序列化类型

### 🔒 约束 P2 · SSE 字段约定（前后端契约，不可更改）

后端流式输出的每个 chunk 只包含以下三种字段之一，前端解析逻辑（第 8 章）严格依赖：

| 字段 | 含义 | 前端处理 |
|---|---|---|
| `stage` | 当前执行阶段（字符串） | 渲染步骤列表 |
| `result` | 最终查询结果（**数组**） | 渲染表格 |
| `error` | 错误信息（字符串） | 渲染错误消息 |

> `result` 必须是数组（`Array.isArray(data.result)` 判断），这是前端渲染表格的前提。

### 🔒 约束 P3 · 生命周期统一管理

`lifespan` 必须在应用**启动时统一 init**、**关闭时统一 close** 全部客户端：
- init：embedding / qdrant / es / meta_mysql / dw_mysql
- close：qdrant / es / meta_mysql / dw_mysql（embedding 本地加载，无 close）
- lifespan 全程只执行一次，不是每个请求都触发

### 🔒 约束 P4 · request_id 中间件

中间件为每个请求生成唯一 `request_id`，`request_id_ctx_var.set(uuid.uuid4())`，复用 T4 已实现的 `inject_request_id` 日志注入，实现并发请求的日志追踪。

### 🔒 约束 P5 · 依赖注入

`QueryService` 通过 `Depends(get_query_service)` 注入，内部用子依赖（yield 依赖）组装各 repository 与 session：
- session 用 `async with session_factory() as session: yield session`（流式期间保持连接）
- llm / embedding / repository 均从依赖链注入，不在 QueryService 内直接实例化全局单例

### 🔒 约束 P6 · context/state 完整性

- QueryService 组装 `DataAgentContext` 时**必须包含 `llm` 字段**（我们改进了 context，文档原实现缺失）
- `DataAgentState` 用**完整字段初始化**（复用 E2E 的 `_make_state`），不是文档的 `DataAgentState(query=query)` 只给 query

## 发现的文档隐患（Apply 阶段修正）

1. **QueryService 的 DataAgentContext 缺 llm**：文档 7.4.1 构造 context 时没有 llm（文档原 context 不含 llm）。我们的 context 已改进（含 llm），Apply 时必须补上，否则 recall/filter/generate 节点访问 `runtime.context["llm"]` 会 KeyError。
2. **embedding 类型不一致**：文档用 `HuggingFaceEndpointEmbeddings`（远程推理服务），我们已改为 `HuggingFaceEmbeddings`（本地）。dependencies 的类型注解要用实际的 HuggingFaceEmbeddings。
3. **state 初始化不完整**：文档 `DataAgentState(query=query)` 只给 query，其余字段缺失。需用完整字段初始化（如 E2E 脚本）。
4. **目录名不一致**：文档 `app/repository`（单数）/ `app/service`（单数），实际工程是 `app/repositories`（复数）/ `app/services`（复数），以实际为准。
5. **log.py / context.py 已实现**：文档 7.3.2 的 log.py 和 context.py 代码，我们 T4 已实现（inject_request_id + SYSTEM 兜底），本阶段不重复编写，只新增中间件。

## 技术栈锁定

FastAPI + StreamingResponse + SSE（`text/event-stream`）+ Pydantic BaseModel + ContextVar（已实现）。
