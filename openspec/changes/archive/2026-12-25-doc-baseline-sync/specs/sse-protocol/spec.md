## MODIFIED Requirements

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
