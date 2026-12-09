# 主基线契约 · SSE 协议（Server-Sent Events）

> 本文档是**已合并的基线契约**，所有后端流式接口与前端解析逻辑必须遵守。
> 变更历史：升级一新增 `sql` 字段，由 `stage/result/error` 三字段扩展为四字段。
> 版本 v2：字段分级（L0/L1），新增登记表与"忽略未知字段"要求。

## 传输协议

- MIME 类型：`text/event-stream`
- 每条消息格式：`data: {json}\n\n`（**末尾两个换行符**是 SSE 消息边界）
- 心跳：长时间无数据时发送 `: ping\n\n`（冒号开头的 SSE 注释行，客户端忽略，仅保活）
- 序列化：`json.dumps(obj, ensure_ascii=False, default=str)`（`ensure_ascii=False` 保留中文，`default=str` 兜底 datetime 等不可序列化类型）

## [L0] 核心字段（4 个，平级互斥，每个 chunk 仅含其一）

| 字段 | 类型 | 含义 | 推送来源 |
|---|---|---|---|
| `stage` | `string` | 执行阶段进度 | 各 Agent 节点 |
| `sql` | `string` | 生成的纯净 SQL | generate_sql / correct_sql 节点 |
| `result` | `array` | 最终查询结果（数组） | execute_sql 节点 |
| `error` | `string` | 错误信息 | QueryService 异常兜底 |

### 字段约束细则

1. **stage**：前端据此渲染步骤列表。值为固定中文文案（如「提取查询关键词」「生成SQL」等）。
2. **sql**：必须为 `extract_sql()` 清洗后的纯净 SQL；推送时机在「生成SQL/修正SQL」之后、「校验SQL合法性」之前。前端用 `textContent` 渲染（防 XSS）。
3. **result**：**必须是数组**（`Array.isArray(data.result)` 是前端渲染表格的前提）；每项为扁平 dict（列名 → 值）。
4. **error**：QueryService 捕获一切异常后 `yield {"error": str(e)}`，**绝不允许抛 HTTP 500 断开连接**（否则前端白屏卡死）。

## [L1] 扩展字段登记表

未登记即推送 = 违规。新增字段必须在此登记，并说明"谁消费、前端如何降级"。

| 字段 | 类型 | 含义 | 消费者 | 前端降级 | 状态 |
|---|---|---|---|---|---|
| （当前为空） | | | | | |

## [L2] 文案

`stage` 的具体中文文案属 L2，前端**不得**用文案做逻辑分支。

## 前端解析契约

- 用 `fetch` + `ReadableStream` + `TextDecoder` 读取响应体。
- 按 `\n\n` 切分事件块，提取 `data: ` 行，`JSON.parse` 后按字段分派渲染。
- 忽略以 `:` 开头的注释行（心跳）。
- 兜底：`\n\n` 切分后残留的不完整事件，留待下一 chunk 拼接。
- **忽略未知字段**：解析时对未登记字段一律忽略，不得因未知字段报错或中断渲染。

## 验收标准（基线）

- [ ] 响应 Content-Type 为 `text/event-stream`
- [ ] 每 chunk 格式 `data: {...}\n\n`，中文不转义
- [ ] 4 字段平级互斥，字段名不可更改
- [ ] 异常兜底返回 error，不抛 500
- [ ] 前端正确解析并渲染 4 字段
- [ ] 未知字段不得导致前端报错
- [ ] 登记表与后端推送字段一致
