// ChartPanel：结果展示（单值卡片 / 柱状图 / 表格 / 空状态）

import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
import { analyzeResult } from '../lib/chartMapping';
import { formatNumber, isNumeric } from '../lib/format';

function ResultTable({ rows }: { rows: Record<string, unknown>[] }) {
  if (rows.length === 0) return null;
  const columns = Object.keys(rows[0]);
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr>
            {columns.map((c) => (
              <th
                key={c}
                className="border-b border-slate-200 bg-slate-50 px-3 py-2 text-left font-semibold text-slate-700"
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="hover:bg-slate-50">
              {columns.map((c) => {
                const v = row[c];
                return (
                  <td
                    key={c}
                    className="border-b border-slate-100 px-3 py-2 text-slate-700"
                  >
                    {isNumeric(v) ? formatNumber(v) : String(v ?? '')}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ChartPanel({ result }: { result: Record<string, unknown>[] | null }) {
  const chartRef = useRef<HTMLDivElement>(null);
  const view = analyzeResult(result);

  const chartData = view.type === 'chart' ? view.data : null;

  useEffect(() => {
    if (!chartData || !chartRef.current) return;
    const chart = echarts.init(chartRef.current);
    chart.setOption({
      xAxis: {
        type: 'category',
        data: chartData.xAxis,
        axisLine: { lineStyle: { color: '#cbd5e1' } },
        axisLabel: { color: '#64748b' },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: '#f1f5f9' } },
        axisLabel: { color: '#64748b', formatter: (v: number) => formatNumber(v) },
      },
      series: [
        {
          type: 'bar',
          data: chartData.series,
          name: chartData.metricName,
          barMaxWidth: 42,
          itemStyle: {
            borderRadius: [6, 6, 0, 0],
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: '#6366f1' },
              { offset: 1, color: '#a5b4fc' },
            ]),
          },
          emphasis: {
            itemStyle: { color: '#4f46e5', shadowBlur: 12, shadowColor: 'rgba(79,70,229,0.4)' },
          },
        },
      ],
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        valueFormatter: (v: unknown) => formatNumber(v),
      },
      grid: { left: 56, right: 24, top: 32, bottom: 48 },
      // 呼吸感：弹性加载动画
      animationDuration: 1500,
      animationEasing: 'elasticOut',
      animationDelay: (idx: number) => idx * 100,
    });
    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      chart.dispose();
    };
  }, [chartData]);

  if (view.type === 'empty') {
    const text =
      view.reason === 'null_value'
        ? '该条件下无数据（聚合结果为空）'
        : '查询没有返回任何记录';
    return (
      <div className="rounded-lg bg-white p-6 text-center text-sm text-slate-400">
        {text}
      </div>
    );
  }

  if (view.type === 'single') {
    return (
      <div className="rounded-2xl bg-gradient-to-br from-indigo-50 to-white p-6 text-center shadow-md">
        <div className="text-sm text-slate-500">{view.label}</div>
        <div className="mt-2 bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-5xl font-bold text-transparent">
          {formatNumber(view.value)}
        </div>
      </div>
    );
  }

  if (view.type === 'table') {
    return (
      <div className="rounded-lg bg-white p-3 shadow-sm">
        <ResultTable rows={view.rows} />
      </div>
    );
  }

  return (
    <div className="rounded-lg bg-white p-2 shadow-sm">
      <div ref={chartRef} className="h-72 w-full" />
    </div>
  );
}
