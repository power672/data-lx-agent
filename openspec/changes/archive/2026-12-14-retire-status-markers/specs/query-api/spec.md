## MODIFIED Requirements

### Requirement: 请求体契约（QuerySchema）
请求体 SHALL 按 QuerySchema 校验：`query` 与 `thread_id` 必填，`scope` 必须是身份辖域的子集。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | `string` | 是 | 用户自然语言问题 |
| `thread_id` | `string` | 是 | 会话标识，前端 `crypto.randomUUID()` 生成，同一会话多轮共享 |
| `scope` | `string` | 否 | 调用方期望的辖域；服务端**必须校验其为身份辖域的子集**，越界即拒 |
| `as_of` | `string` | 否 | yyyyMMdd，评测用时间基准；未传用服务端时钟。L1 扩展，B3 后新增 |

请求示例：
```json
{
  "query": "华东区2025年的销售额是多少？",
  "thread_id": "3f2c1a0e-9b8d-4e5f-8a7b-6c5d4e3f2a1b"
}
```

#### Scenario: 必填项缺失
- **WHEN** 请求体缺 `query` 或 `thread_id`
- **THEN** 校验失败，请求不被受理

#### Scenario: scope 越界
- **WHEN** 传入的 `scope` 超出调用者身份辖域
- **THEN** 拒绝该请求，不放行越界范围
