# 验收结论：result-polish（T1–T3）

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-05 |
| 实现范围 | T1 数字格式化 / T2 空态与 NULL / T3 文案清理 |
| 证据来源 | tsc 编译、Playwright 界面实测、全仓 grep、Mock 回归 |
| 通过项 | 111808.40002632141 → 111,808.4；`[{销售额: null}]` → 「该条件下无数据（聚合结果为空）」；图表轴与 tooltip 千分位；旧业务词 0 命中；mock 2/2；后端零改动 |
| 未覆盖 / 已知缺口 | 未做单位换算（万/亿）；FLOAT 列未迁移为 DECIMAL，精度问题仍在数据层，仅展示层收敛 |
| 对应基线 | openspec/specs/sse-protocol.md（四字段未变）；project.md E2 |
