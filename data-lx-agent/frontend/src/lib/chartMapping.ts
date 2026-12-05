// Echarts 图表数据映射（遵循 openspec/changes/upgrade-react-echarts/specs/chart-mapping.md）

import { isNumeric } from './format';

export interface ChartData {
  dimName: string;
  metricName: string;
  xAxis: string[];
  series: number[];
}

export type ViewSpec =
  | { type: 'empty'; reason: 'no_rows' | 'null_value' }
  | { type: 'single'; label: string; value: number }
  | { type: 'chart'; data: ChartData }
  | { type: 'table'; rows: Record<string, unknown>[] };

/**
 * result 数组 → Echarts 柱状图数据。
 * 自动定位首个非数值列（维度）与首个数值列（度量）。
 */
export function resultToChart(
  result: Record<string, unknown>[],
): ChartData | null {
  if (!result || result.length === 0) return null;
  const keys = Object.keys(result[0]);
  if (keys.length < 2) return null; // 至少 1 维度 + 1 度量
  const metricKey = keys.find((k) => isNumeric(result[0][k]));
  const dimKey = keys.find((k) => !isNumeric(result[0][k]));
  if (!metricKey || !dimKey) return null;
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
  // a) 空数组
  if (!result || result.length === 0) return { type: 'empty', reason: 'no_rows' };

  const keys = Object.keys(result[0]);

  // b) 所有行所有值都是 null/undefined → 聚合结果为空
  const allNull = result.every((row) =>
    keys.every((k) => row[k] === null || row[k] === undefined),
  );
  if (allNull) return { type: 'empty', reason: 'null_value' };

  // c) 用 isNumeric 划分度量列/维度列（数字字符串算度量）
  const metricCols = keys.filter((k) => isNumeric(result[0][k]));
  const dimCols = keys.filter((k) => !isNumeric(result[0][k]));

  // d) 单值：1 行 1 列且是度量 → 大数字卡片
  if (result.length === 1 && keys.length === 1 && metricCols.length === 1) {
    return { type: 'single', label: keys[0], value: Number(result[0][keys[0]]) };
  }

  // e) 分组聚合：1 维度 + 1 度量 → 柱状图
  if (metricCols.length === 1 && dimCols.length === 1) {
    const data = resultToChart(result);
    if (data) return { type: 'chart', data };
  }

  // f) 其他（多列 / 多度量 / 非数值）→ 表格
  return { type: 'table', rows: result };
}
