# Proposal: 升级一 · 展示 SQL 细节

## Why

当前前端只能看到执行进度（stage）和最终结果（result），看不到系统生成的底层 SQL。用户无法感知 NL2SQL 的「生成 SQL」这一核心环节，也难以排查问题。

## What

在 SSE 流中新增 `sql` 字段，前端增加折叠的「查看底层执行 SQL」区域，实时展示生成的 SQL，并支持一键复制。

## 改动点

### 后端

1. `app/agent/nodes/generate_sql.py`：拿到纯净 SQL 后，`writer({"sql": sql})` 推送流式事件，再 `return {"sql": sql}`。
2. `app/agent/nodes/correct_sql.py`：修正 SQL 后，`writer({"sql": corrected_sql})` 推送，再 return。

### 前端（test_client.html）

1. 「执行进度」下方新增 `<details>` / `<summary>` 折叠区，标题「查看底层执行 SQL」。
2. 展开后 `<pre><code>` 展示 SQL，代码编辑器样式。
3. 右上角「一键复制」按钮，`navigator.clipboard.writeText()` 复制，成功后按钮变「已复制！」。
4. SSE 解析逻辑监听 `sql` 字段，更新到代码块，默认折叠。

## 约束

- **SSE 字段扩展**：新增 `sql` 字段（第 4 个字段），与 stage / result / error 平级。前端解析逻辑需同步支持，但**不改动已有三个字段的契约**。
- **推送时机**：SQL 推送必须在「生成/修正 SQL」阶段，早于「校验」和「执行」阶段，让用户先看到 SQL。
- **前端安全**：SQL 内容用 `textContent` 写入（防 XSS），不用 `innerHTML`。
- **复制兼容**：`navigator.clipboard.writeText` 需在安全上下文（http/https/localhost）下可用；file:// 协议下可能受限，需做 fallback 或提示。

## 验收标准

- [ ] generate_sql / correct_sql 推送 `{"sql": ...}` 流式事件
- [ ] SSE 流中出现 `data: {"sql": "..."}`
- [ ] 前端折叠区默认折叠，展开展示 SQL（等宽字体代码块）
- [ ] 一键复制成功，按钮变「已复制！」
- [ ] 已有 stage / result / error 三个字段不受影响
