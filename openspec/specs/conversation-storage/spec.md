# 主基线契约 · 会话存储（chat 库）

> 落地 project.md 约束 C1（三库分离）与 E4（chat_history 来自 MySQL）。所有会话读写必须遵守。

## 存储位置
- 独立 MySQL 库 `chat`，与 `meta`（元数据）、`dw`（数仓只读）物理隔离
- 两张表：`conversation`、`chat_turn`

## 表契约
- `conversation`：`thread_id` 主键、`title`、`owner_id`（v2 新增）、`created_at`、`updated_at`
- `chat_turn`：`(thread_id, turn_no)` 唯一；`query` / `sql_text` / `result_json` / `error_text`
- `result_json` 是 JSON 数组字符串，序列化时带 `default=str` 兜底 Decimal

## [L0] 归属契约（status: 待实现 M1）

- 读取/删除必须校验 `owner_id` 与当前用户一致，否则 `404`（不返回 403，避免探测）。
- 历史数据 `owner_id` 为空时，仅允许同一 `thread_id` 的创建者访问；无法判定则视为不可访问。

## 读取契约
- `chat_history` = 最近 5 轮（query + sql），唯一来源是 MySQL
- MemorySaver 仅作图运行时状态，不得再作为历史来源

## 写入契约
- 流结束后写入；写库失败只记日志，不影响 SSE
- 客户端断开且既无 sql 也无 error 时不写
- 首轮自动建 conversation，`title` = 问题前 20 字

## API 契约
- `GET /api/conversations`、`GET /api/conversations/{thread_id}`、`DELETE /api/conversations/{thread_id}`
- 不得改变 `/api/query` 的 SSE 四字段契约

## 前端契约
- localStorage 键：`dwx_thread_id`
- 刷新恢复、切换会话前先 abort 进行中的请求

## 已知限制
- 真实数仓 DECIMAL 经 default=str 变字符串，`analyzeResult` 会判为维度列，图表降级为表格
- `DECIMAL` 经 `default=str` 变字符串；前端 `isNumeric` 需将数字字符串视为度量，否则图表降级为表格。
- 知识库重建（truncate meta）期间发起的查询可能短暂失败（meta 表为空）
