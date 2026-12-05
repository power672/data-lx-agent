# 验收结论：api-interface（T17–T21）

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-04 |
| 实现范围 | T17 接口层 / T18 依赖注入 / T19 生命周期 / T20 入口装配 / T21 集成测试 |
| 证据来源 | 启动日志；curl 请求的 SSE 原始输出；两个请求 request_id 对比 |
| 通过项 | POST /api/query 返回 text/event-stream；完整 stage 序列 + result 数组；异常兜底 yield error；心跳 : ping；lifespan 统一 init/close；request_id 并发隔离；CORS 放行；thread_id 多轮记忆 |
| 未覆盖 / 已知缺口 | 未做并发压测；无鉴权（Out of Scope） |
| 对应基线 | openspec/specs/sse-protocol.md；openspec/specs/query-api.md |
