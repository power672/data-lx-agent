# Spec: T4 日志模块

## 目标

基于 Loguru 建立统一日志系统，支持控制台 + 文件双输出，并通过 ContextVar 在异步/并发请求下注入 `request_id`，实现请求级日志追踪。

## 需求

### 1. Loguru 配置（app/core/log.py）

- 移除 Loguru 默认的控制台 handler，避免重复输出。
- 日志格式包含：时间、级别、`request_id`、文件名:行号、消息。
- 控制台输出：根据 `app_config.logging.console.enable` 开关，级别 `INFO`。
- 文件输出：根据 `app_config.logging.file.enable` 开关，路径 `logs/`，级别 `INFO`，轮转 `10 MB`，保留 `7 days`。

### 2. request_id 上下文（app/core/context.py）

- 定义 `ContextVar`：`request_id_ctx_var`，默认值 `1`。
- 提供设置/获取 `request_id` 的工具函数。
- 通过 Loguru 的 `patcher`（或等价机制）在每条日志输出前注入当前 `request_id`。
- **兜底逻辑**：`inject_request_id` 的 patcher 中，若 `request_id_ctx_var.get()` 未取到值（如默认值缺失或被误删），必须给出 `default="SYSTEM"`（或随机 UUID）兜底，**确保日志格式化永不报错**。

### 3. 线程/异步安全

- 在异步并发场景下，不同请求的 `request_id` 互不串扰（ContextVar 隔离）。
- 日志调用统一暴露 `logger` 对象（`from app.core.log import logger`）。

## 验收标准

**Given** 日志模块已初始化，配置开启控制台 + 文件

**When** 调用 `logger.info("test message")`

**Then**
- [ ] 控制台输出一条日志，含 `request_id`
- [ ] `logs/` 目录下生成日志文件，内容含该条日志

**When** 在异步并发中为两个不同请求设置不同 `request_id` 并各打印日志

**Then**
- [ ] 两条日志各自携带正确的 `request_id`，互不串扰

**When** `app_config.logging.file.enable = false`

**Then**
- [ ] 不产生文件日志输出

**When** `request_id_ctx_var` 未设置任何值时调用 `logger.info("...")`

**Then**
- [ ] 日志正常输出，request_id 显示为兜底值（`SYSTEM` 或随机 UUID），无格式化报错

---

## 明确不在本任务范围

- 不实现中间件自动生成 request_id（属于 API 层，后续任务交付）
