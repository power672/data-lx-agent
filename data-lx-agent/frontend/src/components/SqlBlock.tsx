// SqlBlock：折叠的 SQL 展示 + 一键复制

import { useState } from 'react';

export function SqlBlock({ sql }: { sql: string | null }) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    if (!sql) return;
    try {
      await navigator.clipboard.writeText(sql);
    } catch {
      // file:// 或非安全上下文降级
      const textarea = document.createElement('textarea');
      textarea.value = sql;
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (!sql) return null;

  return (
    <details className="rounded-lg border border-slate-200 bg-white shadow-sm">
      <summary className="cursor-pointer select-none list-none px-4 py-3 text-sm font-semibold text-slate-800">
        <span className="mr-1 text-slate-400">▸</span> 查看底层执行 SQL
      </summary>
      <div className="relative border-t border-slate-200">
        <button
          onClick={copy}
          className="absolute right-3 top-3 rounded border border-white/20 bg-slate-800/85 px-2.5 py-1 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
        >
          {copied ? '已复制！' : '一键复制'}
        </button>
        <pre className="overflow-x-auto bg-slate-900 p-4 pr-24 text-[13px] leading-relaxed">
          <code className="whitespace-pre-wrap break-all font-mono text-slate-100">
            {sql}
          </code>
        </pre>
      </div>
    </details>
  );
}
