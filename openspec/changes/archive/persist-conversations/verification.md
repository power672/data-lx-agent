# 验收结论：persist-conversations（T1–T6）

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-04 |
| 实现范围 | T1 存储层 / T2 服务层 / T3 API / T4 前端 / T5 集成验收 / T6 基线同步 |
| 证据来源 | 直连 MySQL 查 chat 库；HTTP 调三个端点；浏览器与 Playwright 实测；app.log |
| 通过项 | 刷新与重启后历史保留；会话列表/切换/删除可用；切换后多轮承接正确（COUNT 而非 SUM）；chat 与 meta 物理隔离（重建知识库前后 chat_turn=7 不变）；SSE 四字段无回归；thread_id 已进日志；Decimal 落库不再抛异常 |
| 未覆盖 / 已知缺口 | Decimal→字符串导致图表降级（待接真实数仓时统一归一化）；知识库重建期间查询会短暂失败（并发时序，未加互斥）；MemorySaver 仍在但仅作运行时；无单元测试 |
| 对应基线 | openspec/specs/conversation-storage.md；project.md C1/E4 |
