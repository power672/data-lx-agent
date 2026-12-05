// ChatInput：底部输入框 + 发送按钮（含 loading 状态防重复点击）

import { useState } from 'react';

export function ChatInput({
  loading,
  onSend,
}: {
  loading: boolean;
  onSend: (query: string) => void;
}) {
  const [input, setInput] = useState('');

  const handleSend = () => {
    if (!input.trim() || loading) return;
    onSend(input);
    setInput('');
  };

  return (
    <div className="flex gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-lg transition hover:shadow-xl">
      <input
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={(e) => e.key === 'Enter' && handleSend()}
        placeholder="请输入业务问题，例如：华东区2025年的销售额是多少？"
        className="flex-1 rounded-xl border border-transparent px-3 py-2.5 text-sm outline-none transition focus:border-indigo-300 focus:bg-indigo-50/50"
      />
      <button
        onClick={handleSend}
        disabled={loading}
        className="flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-indigo-300"
      >
        {loading && (
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />
        )}
        {loading ? '查询中…' : '发送'}
      </button>
    </div>
  );
}
