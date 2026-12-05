# Spec: SSE 新增 sql 字段（升级一 · 展示 SQL 细节）

## 目标

在 SSE 流中新增 `sql` 字段，让前端实时展示系统生成的底层 SQL，支持折叠查看与一键复制。

## 数据契约

### SSE 字段变更

SSE 流中每个 chunk 为单个 JSON 对象，字段从 3 个扩展为 4 个（**平级、互斥，每 chunk 仅含其一**）：

| 字段 | 类型 | 含义 | 推送节点 |
|---|---|---|---|
| `stage` | `string` | 执行阶段进度 | 各节点 |
| `sql` | `string` | 生成的纯净 SQL（**新增**） | generate_sql / correct_sql |
| `result` | `array` | 最终查询结果 | execute_sql |
| `error` | `string` | 错误信息 | QueryService 兜底 |

### sql 字段格式约束

- **内容**：必须是 `extract_sql()` 清洗后的**纯净 SQL**（已剥离 Markdown 代码块、前置废话、注释），不是 LLM 原始输出。
- **推送时机**：必须在 `stage: "生成SQL"`（或 `stage: "SQL修正"`）之后、`stage: "校验SQL合法性"` 之前推送。
- **推送代码**：`writer({"sql": sql})`，通过 `stream_mode="custom"` 流式输出。

### 前端渲染契约

- 折叠区：`<details>` + `<summary>`，标题「查看底层执行 SQL」，**默认折叠**。
- 代码块：`<pre><code>`，深色代码编辑器样式；`white-space: pre-wrap` + `word-break: break-all`（长 SQL 自动换行）。
- 复制按钮：右上角 `position: absolute`，`navigator.clipboard.writeText()` 复制，降级用 `document.execCommand('copy')`。
- **安全**：SQL 用 `textContent` 写入（防 XSS），禁止 `innerHTML` 拼接 SQL。

## 验收标准

- [ ] generate_sql / correct_sql 推送 `{"sql": ...}`，时机正确
- [ ] SSE 流出现 `data: {"sql": "..."}`，内容为纯净 SQL
- [ ] 前端折叠区默认折叠，展开显示等宽字体代码块
- [ ] 复制成功，按钮变「已复制！」
- [ ] 已有 stage / result / error 三字段不受影响
- [ ] SQL 含 `<`/`>` 等字符时不被当作 HTML 执行（textContent 写入）
