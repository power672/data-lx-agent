// 数字格式化与判定（展示层，不改变原始数据）

export function isNumeric(v: unknown): boolean {
  if (typeof v === 'number') return Number.isFinite(v);
  if (typeof v === 'string') return /^-?\d+(\.\d+)?$/.test(v.trim());
  return false;
}

export function formatNumber(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') {
    return Number.isFinite(v)
      ? v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
      : String(v);
  }
  if (typeof v === 'string' && /^-?\d+(\.\d+)?$/.test(v.trim())) {
    return Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 });
  }
  return String(v);
}
