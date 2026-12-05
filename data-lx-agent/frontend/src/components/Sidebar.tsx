// Sidebar：侧边栏（标题 + 新建会话 + 会话列表 + 会话信息）

import type { ConversationSummary } from '../types';

function formatTime(iso: string): string {
  const d = new Date(iso);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  const hh = String(d.getHours()).padStart(2, '0');
  const mi = String(d.getMinutes()).padStart(2, '0');
  return `${mm}-${dd} ${hh}:${mi}`;
}

export function Sidebar({
  conversations,
  activeId,
  onSelect,
  onDelete,
  onNewThread,
}: {
  conversations: ConversationSummary[];
  activeId: string;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onNewThread: () => void;
}) {
  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-slate-200 bg-white p-4">
      <h1 className="text-lg font-bold text-slate-900">数仓灵犀</h1>
      <p className="mt-1 text-xs text-slate-500">NL2SQL + RAG 智能数据问答</p>

      <button
        onClick={onNewThread}
        className="mt-5 w-full rounded-lg bg-indigo-600 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700"
      >
        + 新建会话
      </button>

      {/* 会话列表（可滚动） */}
      <div className="mt-4 flex-1 overflow-y-auto">
        {conversations.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">暂无历史会话</div>
        ) : (
          conversations.map((c) => (
            <div
              key={c.thread_id}
              onClick={() => onSelect(c.thread_id)}
              className={`group relative mb-1 flex cursor-pointer items-center rounded-lg px-3 py-2 transition ${
                c.thread_id === activeId ? 'bg-indigo-50' : 'hover:bg-slate-100'
              }`}
            >
              {/* 当前会话左侧色条 */}
              {c.thread_id === activeId && (
                <span className="absolute left-0 top-0 h-full w-1 rounded-l-lg bg-indigo-600" />
              )}
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm text-slate-800">
                  {c.title || '未命名会话'}
                </div>
                <div className="text-xs text-slate-400">{formatTime(c.updated_at)}</div>
              </div>
              {/* 删除图标（hover 才显示） */}
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onDelete(c.thread_id);
                }}
                className="ml-2 hidden text-slate-400 transition hover:text-red-600 group-hover:block"
                title="删除会话"
              >
                🗑
              </button>
            </div>
          ))
        )}
      </div>

      {/* 会话信息（普通间距，不贴底） */}
      <div className="mt-4 space-y-1 text-xs text-slate-400">
        <div className="break-all">会话 ID：{activeId}</div>
        <div>多轮对话记忆已开启</div>
      </div>
    </aside>
  );
}
