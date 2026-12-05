# Spec: Echarts 图表数据映射设计（升级三）

## 目标

把后端返回的 `result: list<dict>` 自动分析并映射为最合适的 Echarts 图表，让 NL2SQL 查询结果「可读、可视」。

## 核心分析函数（analyzeResult）

输入 `result: list<dict>`，输出 `ViewSpec`（决定渲染形态）。

```javascript
function analyzeResult(result) {
  if (!result || result.length === 0) {
    return { type: 'empty' };                 // 空结果
  }
  const keys = Object.keys(result[0]);
  // 按首行值的类型区分：数值 → 度量，非数值 → 维度
  const metricCols = keys.filter(k => typeof result[0][k] === 'number');
  const dimCols = keys.filter(k => typeof result[0][k] !== 'number');

  // 1. 单值：单行单列数值 → 大数字卡片
  if (result.length === 1 && keys.length === 1 && metricCols.length === 1) {
    return { type: 'single', label: keys[0], value: result[0][keys[0]] };
  }

  // 2. 分组聚合：恰好 1 维度 + 1 度量 → 图表
  if (metricCols.length === 1 && dimCols.length === 1) {
    return {
      type: 'chart',
      dim: dimCols[0],
      metric: metricCols[0],
      rows: result,
    };
  }

  // 3. 其他（多列/多度量/非数值）→ 表格
  return { type: 'table', rows: result };
}
```

## 渲染形态映射

| ViewSpec.type | 触发条件 | 渲染 |
|---|---|---|
| `empty` | 空数组 | 空状态提示 |
| `single` | 单行单列数值 | 大数字卡片（label + value） |
| `chart` | 1 维度 + 1 度量 | 柱状图 / 饼图 |
| `table` | 其他 | HTML 表格 |

## 图表类型决策（chart 形态内）

- **默认柱状图（bar）**：维度作 x 轴（类目），度量作 y 轴（数值），适合「各地区销售额」分组聚合。
- **饼图（pie）**：当维度去重数 ≤ 8 且度量为占比类语义（如占比、比例、率）时可选饼图；否则用柱状图。

> 首版简化：chart 形态统一用柱状图，饼图作为后续可选项（避免过度设计）。

## Echarts 配置映射

```javascript
// 柱状图（bar）
const option = {
  xAxis: { type: 'category', data: rows.map(r => r[dim]) },
  yAxis: { type: 'value' },
  series: [{ type: 'bar', data: rows.map(r => r[metric]), name: metric }],
  tooltip: { trigger: 'axis' },
};

// 饼图（pie，可选）
const option = {
  series: [{ type: 'pie', data: rows.map(r => ({ name: r[dim], value: r[metric] })) }],
  tooltip: { trigger: 'item' },
};
```

## 数据映射示例

### 示例 1：单值 → 大数字卡片

```json
[{"total_revenue": 1998.0}]
```
→ `{ type: 'single', label: 'total_revenue', value: 1998.0 }`

### 示例 2：分组聚合 → 柱状图

```json
[{"region_name": "西南", "total_amount": 1998.0},
 {"region_name": "华东", "total_amount": 299.0}]
```
→ `{ type: 'chart', dim: 'region_name', metric: 'total_amount', rows: [...] }`
→ x 轴：西南/华东，y 轴：1998.0/299.0

### 示例 3：复杂结果 → 表格

```json
[{"region_name": "西南", "order_count": 1, "total_amount": 1998.0}, ...]
```
（多列，含 2 个度量）→ `{ type: 'table', rows: [...] }`

## 约束与降级

- **降级原则**：Echarts 加载失败 / 数据形态不适合图表时，一律降级为表格展示，不阻塞主流程。
- **数字格式化**：数值保留合理精度（浮点保留 2 位小数），空值显示 `-`。
- **度量判断**：仅以首行值的 `typeof === 'number'` 为准，避免遍历全量数据。

## 验收标准

- [ ] `analyzeResult` 对 4 种形态返回正确 ViewSpec
- [ ] 单值渲染大数字卡片
- [ ] 分组聚合渲染柱状图（维度 x 轴、度量 y 轴）
- [ ] 复杂结果渲染表格
- [ ] 图表失败降级为表格
