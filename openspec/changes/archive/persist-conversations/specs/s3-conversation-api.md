# Spec: S3 会话 REST API

## 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/conversations` | 会话列表（按 updated_at 倒序，默认 50 条） |
| GET | `/api/conversations/{thread_id}` | 单会话的全部轮次 |
| DELETE | `/api/conversations/{thread_id}` | 删除会话及其轮次 |

## 响应结构

**GET /api/conversations**
```json
[{"thread_id": "uuid", "title": "西南地区的旅游总收入是多少", "turn_count": 3, "updated_at": "2026-12-04T18:30:00"}]
```

**GET /api/conversations/{thread_id}**
```json
{
  "thread_id": "uuid",
  "title": "...",
  "turns": [
    {"turn_no": 1, "query": "...", "sql": "SELECT ...", "result": [{"...": 1}], "error": null, "created_at": "..."}
  ]
}
```

**DELETE**
```json
{"deleted": true, "thread_id": "uuid"}
```

## 约束

- 全部为 JSON，非 SSE；不得影响 `/api/query` 的流式契约（S3）
- 会话不存在时：GET 返回 404；DELETE 返回 404
- `result` 必须反序列化为数组（与 SSE 的 `result` 字段语义一致）
- 依赖注入：`get_chat_repository` 用 yield 依赖提供 session，与现有 meta/dw 依赖同构

## 前端契约

- 列表项标题为空时显示「未命名会话」
- `turn_count` 用于列表右侧显示轮次数

## 验收标准

- [ ] 三个端点均返回上述结构
- [ ] 不存在的 thread_id 返回 404 而非 500
- [ ] 列表按 updated_at 倒序
- [ ] GET 单个会话的 turns 按 turn_no 升序
- [ ] `/api/query` 的 SSE 行为无任何变化
