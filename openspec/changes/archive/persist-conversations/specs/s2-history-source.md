# Spec: S2 历史来源切换与落库

## 需求 1 · chat_history 来自 MySQL

**Given** 同一 thread_id 已有 1 轮历史
**When** 发起第二轮查询
**Then** 传给 `generate_sql` 的 `chat_history` 包含上一轮的 query 与 sql

- `QueryService._load_chat_history` 改为调用 `chat_repository.get_recent_turns(thread_id, 5)`
- 不再调用 `graph.aget_state(config)`
- 最多 5 轮，按时间正序拼装

## 需求 2 · 查询完成后落库

**Given** 一次查询正常结束
**When** SSE 流关闭
**Then** `chat_turn` 新增一行：query / sql_text / result_json 齐全，turn_no 递增

**Given** 查询以 error 结束
**When** SSE 流关闭
**Then** 同样落库，`error_text` 有值、`sql_text` 可为空

**Given** 查询被客户端中途断开，且既无 sql 也无 error
**When** 生成器退出
**Then** 不写库（避免产生空轮次）

## 需求 3 · 首轮自动建会话

- 写入第一轮时若 `conversation` 不存在，先插入
- `title` = 首轮问题前 20 个字符（超出截断，不加省略号）

## 需求 4 · 写库失败不阻断

- 落库整段包在 `try/except` 中
- 异常只 `logger.warning`，不改变已推送的 SSE 内容

## 需求 5 · thread_id 进入日志上下文

- 新增 `thread_id_ctx_var`（与 `request_id_ctx_var` 同构，默认 `-`）
- 日志格式包含 thread 字段；未设置时显示 `-`
- `QueryService.query` 入口设置该 contextvar

## 验收标准

- [ ] 第二轮请求能看到第一轮的 query 与 sql（日志或调试输出可证）
- [ ] 成功轮次落库，result_json 可被 `json.loads` 还原为数组
- [ ] 失败轮次落库且 error_text 非空
- [ ] 客户端断开且无 sql/error 时不产生空记录
- [ ] 日志行中出现 thread_id，且同一会话的两条请求 thread_id 相同
