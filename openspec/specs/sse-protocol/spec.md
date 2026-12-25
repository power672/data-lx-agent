# 主基线契约 · SSE 协议（Server-Sent Events）

> 本文档是**已合并的基线契约**，所有后端流式接口与前端解析逻辑必须遵守。
> 变更历史：升级一新增 `sql` 字段，由 `stage/result/error` 三字段扩展为四字段。
> 版本 v2：字段分级（L0/L1），新增登记表与"忽略未知字段"要求。

## Purpose
SSE 协议 SHALL 用固定的四字段与固定的事件边界把执行过程推给前端，
使流式结果可解析、可降级、不因未知字段或异常而白屏。

## Requirements

### Requirement: 传输协议
传输协议 SHALL 用 `text/event-stream`、以 `\n\n` 为消息边界，并在空闲时用注释行保活。

- MIME 类型：`text/event-stream`
- 每条消息格式：`data: {json}\n\n`（**末尾两个换行符**是 SSE 消息边界）
- 心跳：长时间无数据时发送 `: ping\n\n`（冒号开头的 SSE 注释行，客户端忽略，仅保活）
- 序列化：`json.dumps(obj, ensure_ascii=False, default=str)`（`ensure_ascii=False` 保留中文，`default=str` 兜底 datetime 等不可序列化类型）

#### Scenario: 空闲心跳
- **WHEN** 长时间没有数据可推
- **THEN** 发送 `: ping\n\n` 注释行保活，客户端忽略该行

#### Scenario: 中文不转义
- **WHEN** 推送含中文的 JSON
- **THEN** 用 `ensure_ascii=False` 序列化，中文不转义

### Requirement: 核心字段（4 个，平级互斥，每个 chunk 仅含其一） [L0]
核心字段 SHALL 固定为 `stage` / `sql` / `result` / `error` 四个，平级互斥、不可删改。

| 字段 | 类型 | 含义 | 推送来源 |
|---|---|---|---|
| `stage` | `string` | 执行阶段进度 | 各 Agent 节点 |
| `sql` | `string` | 生成的纯净 SQL | generate_sql / correct_sql / plan_analysis（固定模板） |
| `result` | `array` | 最终查询结果（数组） | execute_sql 节点 |
| `error` | `string` | 错误信息 | QueryService 异常兜底 |

**字段约束细则**

1. **stage**：前端据此渲染步骤列表。值为固定中文文案（如「提取查询关键词」「生成SQL」等）。
2. **sql**：必须为 `extract_sql()` 清洗后的纯净 SQL；推送时机在「生成SQL / 模板命中 / 修正SQL」之后、「校验SQL合法性」之前。前端用 `textContent` 渲染（防 XSS）。
3. **result**：**必须是数组**（`Array.isArray(data.result)` 是前端渲染表格的前提）；每项为扁平 dict（列名 → 值）。
4. **error**：QueryService 捕获一切异常后 `yield {"error": str(e)}`，**绝不允许抛 HTTP 500 断开连接**（否则前端白屏卡死）。

#### Scenario: 四字段互斥
- **WHEN** 推送任意一个 chunk
- **THEN** 只含 `stage` / `sql` / `result` / `error` 之一，不混装

#### Scenario: 异常走 error 不断连
- **WHEN** QueryService 捕获到异常
- **THEN** `yield {"error": str(e)}`，不抛 HTTP 500，连接不断开

#### Scenario: 固定模板路径也推 sql 帧
- **GIVEN** 问句命中分析模板（贡献度 / 环比骤降 / 跨店离群）
- **WHEN** `plan_analysis` 用固定模板产出 SQL
- **THEN** 推 `sql` 帧，再进入 `inject_scope` → `validate_sql`，不经过 `generate_sql`

### Requirement: 扩展字段登记表 [L1]
扩展字段 SHALL 先登记后推送，未登记即推送视为违规。

未登记即推送 = 违规。新增字段必须在此登记，并说明"谁消费、前端如何降级"。

| 字段 | 类型 | 含义 | 消费者 | 前端降级 | 状态 |
|---|---|---|---|---|---|
| `scope_notice` | object | 被裁剪的列清单与原因 | 前端提示条 | 忽略该帧，不显示提示，不中断渲染 | 已登记（M1b-2） |
| `clarify` | object | 反问用户的澄清请求；对象结构 {"message": string, "dropped": string[]} | 前端澄清卡片 | 渲染为助手侧中性提示条（不是红框、不转 `error` 帧）；`dropped` 非空时列出被剔除的指标名 | 已登记（M1b-2，前端渲染 `frontend-sse-test`） |

#### Scenario: 未登记即违规
- **WHEN** 后端推送登记表中不存在的字段
- **THEN** 视为违规，需先补登记再推送

#### Scenario: 已登记字段可推送
- **WHEN** 后端推送 `scope_notice`
- **THEN** 前端按登记表的降级方式处理（显示提示或忽略），不中断渲染

#### Scenario: 澄清与错误区分
- **WHEN** 后端需要反问而非报错（如请求的指标全部不可见）
- **THEN** 推 `clarify` 帧而非 `error` 帧

#### Scenario: clarify 降级为中性提示条
- **WHEN** 前端收到 `clarify` 帧
- **THEN** 渲染助手侧中性提示条（与用户气泡同色系的 indigo，非红色 error 样式），不中断渲染
- **AND** `dropped` 非空时，逐项列出被剔除的指标名

### Requirement: 文案 [L2]
文案 SHALL 仅用于展示，前端不得用文案做逻辑分支。

`stage` 的具体中文文案属 L2，前端**不得**用文案做逻辑分支。

#### Scenario: 文案不做逻辑
- **WHEN** 前端解析 `stage`
- **THEN** 只用于渲染步骤列表，不按文案内容做逻辑分支

### Requirement: 前端解析契约
前端解析 SHALL 按 `\n\n` 切块、取 `data: ` 行解析，并忽略未知字段与注释行。

- 用 `fetch` + `ReadableStream` + `TextDecoder` 读取响应体。
- 按 `\n\n` 切分事件块，提取 `data: ` 行，`JSON.parse` 后按字段分派渲染。
- 忽略以 `:` 开头的注释行（心跳）。
- 兜底：`\n\n` 切分后残留的不完整事件，留待下一 chunk 拼接。
- **忽略未知字段**：解析时对未登记字段一律忽略，不得因未知字段报错或中断渲染。

#### Scenario: 未知字段被忽略
- **WHEN** 解析到未登记字段
- **THEN** 忽略该字段，不报错、不中断渲染

#### Scenario: 半块留待拼接
- **WHEN** `\n\n` 切分后末尾残留不完整事件
- **THEN** 留待下一个 chunk 拼接后再解析

### Requirement: 验收标准（基线）
验收标准 SHALL 由下列 7 条构成。

- [ ] 响应 Content-Type 为 `text/event-stream`
- [ ] 每 chunk 格式 `data: {...}\n\n`，中文不转义
- [ ] 4 字段平级互斥，字段名不可更改
- [ ] 异常兜底返回 error，不抛 500
- [ ] 前端正确解析并渲染 4 字段
- [ ] 未知字段不得导致前端报错
- [ ] 登记表与后端推送字段一致

#### Scenario: 七项逐条可验
- **WHEN** 执行基线验收
- **THEN** 上列 7 条逐条可复现

### Requirement: 终止帧不变式 [L0]
每个 `/api/query` 响应 SHALL 以且仅以一个终止帧结束：
`result` / `error` / `clarify` 三选一，不得多推，不得零推。
**EOF 不构成终止。** 客户端必须能区分"服务端说完了"与"连接断了"——
这是 SSE 裸协议本身没有约定、必须由本契约补上的一条。
心跳（`: ping` 注释）不是帧，不改变终止语义；**心跳的存在不得导致任何工作被取消**。
保活与超时是两件事：保活只维持连接，超时由独立的总时长上限承担。
一切非正常结束——总超时、校验重试耗尽、守卫拒绝、致命错误——
SHALL 通过终止帧告知，不得静默关闭连接。

#### Scenario: 慢步骤不被心跳杀死
- **WHEN** 任一节点单步耗时超过心跳间隔
- **THEN** 只发送心跳注释，该步骤继续执行，最终仍产出终止帧

#### Scenario: 超时必须有话说
- **WHEN** 整次查询超过总超时（当前 180 秒）
- **THEN** 产出 `error` 帧，文案写明超时，不得静默关闭

#### Scenario: 校验重试耗尽
- **WHEN** SQL 校验连续失败达到重试上限
- **THEN** 产出 `error` 帧，携带最后一次失败原因
