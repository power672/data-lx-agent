# Tasks: 结果展示打磨（T1–T3）

> 状态标记：[x] 已完成 · [ ] 待办
> 只改 frontend/src 与 5 处文案；不动后端逻辑与 SSE 契约。

## T1 · 数字格式化

1. `frontend/src/lib/chartMapping.ts` 或新增 `lib/format.ts`：
   - `formatNumber(v: unknown): string`
   - `isNumeric(v: unknown): boolean`
2. 单值卡片（ChartPanel `single` 分支）用 `formatNumber` 渲染数值
3. 表格单元格用 `formatNumber`
4. ECharts 的 `yAxis.axisLabel.formatter` 与 `tooltip.formatter` 用 `formatNumber`

**验收**
- [x] 111808.40002632141 显示为 `111,808.4`
- [x] 53063.630029678345 显示为 `53,063.63`
- [x] 1998.0 显示为 `1,998`
- [x] 非数值文本原样显示

## T2 · 空态与 NULL

1. `analyzeResult` 增加：
   - 空数组 → `{ type: 'empty', reason: 'no_rows' }`
   - 有行但所有值均为 null → `{ type: 'empty', reason: 'null_value' }`
2. ChartPanel 的 empty 分支按 reason 显示不同文案：
   - `no_rows` → 「查询没有返回任何记录」
   - `null_value` → 「该条件下无数据（聚合结果为空）」
3. 保证空态不渲染坐标轴与表头

**验收**
- [x] 问「西南区2024年的销售额」→ 出现空态文案，不是空白卡片
- [x] 空态区域高度稳定，不塌陷

## T3 · 文案清理（5 处）

| 文件 | 原 | 改为 |
|---|---|---|
| `frontend/src/components/ChatInput.tsx:26` | 请输入数据问题，例如：西南地区的旅游总收入是多少？ | 请输入业务问题，例如：华东区2025年的销售额是多少？ |
| `frontend/src/components/MessageList.tsx:94` | 同上 | 同上 |
| `data-lx-agent/test_agent_mock.py:160` | 查询华南地区旅游收入 | 查询华东区销售额 |
| `data-lx-agent/test_client.html:207` | 西南地区的旅游总收入是多少？ | 华东区2025年的销售额是多少？ |
| `openspec/specs/query-api.md:22` | "query": "西南地区的旅游总收入是多少？" | "query": "华东区2025年的销售额是多少？" |

**验收**
- [x] 全仓扫描 `旅游|跟团游|一日游|游客|目的地`，仅 `openspec/changes/archive/` 命中
- [x] 前端 placeholder 显示零售示例

## DoD

- [x] proposal 验收总纲 5 条满足
- [x] `npx tsc -b` 通过
- [x] Mock 2/2、E2E 6 题数值与改动前一致（只变展示）
