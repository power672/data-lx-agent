# Tasks: 升级一 · 展示 SQL 细节（已归档）

> 本文档为事后补写的任务记录，记录当时实际执行的重构步骤。

## 后端改造 checklist

- [x] 改 `app/agent/nodes/generate_sql.py`：拿到纯净 SQL 后，加 `writer({"sql": sql})` 推送流式事件，再 `return {"sql": sql}`
- [x] 改 `app/agent/nodes/correct_sql.py`：修正 SQL 后，加 `writer({"sql": corrected_sql})`，再 return
- [x] 确认推送时机：在「生成SQL/修正SQL」stage 之后、「校验SQL」stage 之前

## 前端改造 checklist（test_client.html）

- [x] 加折叠区：`<details id="sqlDetails">` + `<summary>查看底层执行 SQL</summary>`，默认折叠
- [x] 加代码块：`<pre><code id="sqlCode">`，深色代码编辑器样式（等宽字体）
- [x] 加复制按钮：右上角「一键复制」，`navigator.clipboard.writeText()` + `execCommand` 降级，成功变「已复制！」
- [x] 监听 sql 字段：`handleData` 里 `else if (data.sql)` 更新 `sqlCode.textContent`
- [x] 防 XSS：SQL 用 `textContent` 写入，不用 innerHTML
- [x] 后续 CSS 修复：`white-space: pre-wrap` + `word-break: break-all` 自动换行，`padding-right: 90px` 避免按钮遮挡

## 验证 checklist

- [x] SSE 输出 `data: {"sql": "SELECT ..."}`，时机正确
- [x] 折叠区默认折叠，展开显示 SQL
- [x] 复制成功，按钮变「已复制！」
