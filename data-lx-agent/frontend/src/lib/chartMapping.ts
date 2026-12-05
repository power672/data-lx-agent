// Echarts 图表数据映射（遵循 openspec/changes/upgrade-react-echarts/specs/chart-mapping.md）

export interface ChartData {
  dimName: string;
  metricName: string;
  xAxis: string[];
  series: number[];
}

export type ViewSpec =
  | { type: 'empty' }
  | { type: 'single'; label: string; value: number }
  | { type: 'chart'; data: ChartData }
  | { type: 'table'; rows: Record<string, unknown>[] };

/**
 * result 数组 → Echarts 柱状图数据。
 * 自动提取第一列为 X 轴（维度），第二列为 Y 轴（度量）。
 * 例：[{region_name: '西南', total_amount: 1998}, ...]
 *   → xAxis: ['西南', ...], series: [1998, ...]
 */
export function resultToChart(
  result: Record<string, unknown>[],
): ChartData | null {
  if (!result || result.length === 0) return null;
  const keys = Object.keys(result[0]);
  if (keys.length < 2) return null; // 至少 1 维度 + 1 度量
  const dimKey = keys[0];
  const metricKey = keys[1];
  return {
    dimName: dimKey,
    metricName: metricKey,
    xAxis: result.map((r) => String(r[dimKey] ?? '')),
    series: result.map((r) => Number(r[metricKey] ?? 0)),
  };
}

/** 分析 result 形态，决定渲染方式（single / chart / table / empty）。 */
export function analyzeResult(
  result: Record<string, unknown>[] | null,
): ViewSpec {
  if (!result || result.length === 0) return { type: 'empty' };
  const keys = Object.keys(result[0]);
  const metricCols = keys.filter((k) => typeof result[0][k] === 'number');
  const dimCols = keys.filter((k) => typeof result[0][k] !== 'number');

  // 单值：单行单列数值 → 大数字卡片
  if (result.length === 1 && keys.length === 1 && metricCols.length === 1) {
    return { type: 'single', label: keys[0], value: result[0][keys[0]] as number };
  }

  // 分组聚合：1 维度 + 1 度量 → 柱状图
  if (metricCols.length === 1 && dimCols.length === 1) {
    const data = resultToChart(result);
    if (data) return { type: 'chart', data };
  }

  // 其他（多列 / 多度量 / 非数值）→ 表格
  return { type: 'table', rows: result };
}
