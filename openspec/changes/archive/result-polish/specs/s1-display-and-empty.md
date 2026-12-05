# Spec: S1 数字格式化与空态契约

## 数字格式化

**Given** 结果为数值或数字字符串
**When** 渲染单值卡片 / 表格单元格 / 图表轴 / tooltip
**Then** 使用千分位分隔，最多保留 2 位小数，不足不补零

规则：
```text
111808.40002632141 → 111,808.4
53063.630029678345 → 53,063.63
"1998.00"          → 1,998
null / undefined   → —
```

- 实现为纯函数 `formatNumber(v: unknown): string`
- 判定数字字符串的正则：`/^-?\d+(\.\d+)?$/`（避免把 `ORD2025...` 之类当数字）
- 不改变原始数据，只改变显示

## 度量列判定

**Given** 某一列的值是数字字符串（如 Decimal 序列化结果）
**When** `analyzeResult` 判断维度列与度量列
**Then** 该列必须被识别为**度量列**

- `isNumeric(v)`：`typeof v === 'number' && Number.isFinite(v)` 或匹配上述正则的字符串
- 该修复同时消除「Decimal 变字符串导致图表降级为表格」的已知限制

## 空态

**Given** 结果数组为空
**When** 渲染
**Then** 显示「查询没有返回任何记录」，不显示空白卡片

**Given** 结果有行但所有度量值为 null
**When** 渲染
**Then** 显示「该条件下无数据（聚合结果为空）」

- 两种情况都走 `analyzeResult` 返回的 `empty` 分支，但 `reason` 不同
- 空态组件不展示坐标轴、不展示表格头

## 验收标准

- [ ] `formatNumber(111808.40002632141) === "111,808.4"`
- [ ] `formatNumber("1998.00") === "1,998"`
- [ ] `formatNumber(null) === "—"`
- [ ] `analyzeResult([{销售额: null}])` 返回 empty
- [ ] `analyzeResult([{x: "1998.00", y: "abc"}])` 把 x 判为度量列
- [ ] 空态不出现空白卡片
