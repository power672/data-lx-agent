import { useEffect } from 'react';
import { Sidebar } from './components/Sidebar';
import { MessageList } from './components/MessageList';
import { ChatInput } from './components/ChatInput';
import { useSSE } from './hooks/useSSE';
import { useConversations } from './hooks/useConversations';
import { getThreadId } from './lib/session';
import type { Message, TurnDTO } from './types';

// TurnDTO → Message 映射（历史恢复渲染）
// 进度统一折叠为一条「历史会话（已完成）」；result 直接透传（后端已反序列化为数组）
function turnToMessage(turn: TurnDTO): Message {
  return {
    id: String(turn.turn_no),
    query: turn.query,
    state: {
      steps: [{ text: '历史会话（已完成）', status: 'success' }],
      sql: turn.sql,
      result: turn.result,
      error: turn.error,
      // clarify（session-write-contract ③）：后端已把反问载荷落进
      // `chat_turn.clarify_json`，刷新后原样还原提示条。
      // 迁移前的历史行该列为 NULL → clarify 为 null，这一轮仍只显示进度条。
      clarify: turn.clarify ?? null,
      loading: false,
    },
  };
}

function App() {
  const {
    threadId,
    current,
    messages,
    send,
    newThread,
    selectThread,
    abort,
    restore,
  } = useSSE();
  const { list, refresh, load, remove } = useConversations();

  // 挂载时：拉列表 + 恢复当前会话的历史消息
  useEffect(() => {
    refresh();
    load(getThreadId()).then((turns) => {
      restore(turns.map(turnToMessage));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 发送：流结束后刷新列表（标题/轮次更新）
  const handleSend = async (query: string) => {
    await send(query);
    refresh();
  };

  // 切换会话：先中止进行中的请求，再加载历史
  const handleSelect = async (id: string) => {
    if (id === threadId) return;
    abort();
    selectThread(id);
    const turns = await load(id);
    restore(turns.map(turnToMessage));
  };

  // 删除会话：确认后删除；若删的是当前会话则自动新建
  const handleDelete = async (id: string) => {
    if (!window.confirm('删除该会话？')) return;
    await remove(id);
    if (id === threadId) {
      newThread();
    }
  };

  return (
    <div className="flex h-screen bg-slate-100 text-slate-900">
      <Sidebar
        conversations={list}
        activeId={threadId}
        onSelect={handleSelect}
        onDelete={handleDelete}
        onNewThread={newThread}
      />
      <main className="flex flex-1 flex-col">
        {/* 消息列表（聊天流，滚动区） */}
        <div className="flex-1 overflow-y-auto p-6">
          <div className="mx-auto max-w-3xl">
            <MessageList messages={messages} current={current} />
          </div>
        </div>
        {/* 底部输入框 */}
        <div className="border-t border-slate-200 bg-white/70 p-4 backdrop-blur">
          <div className="mx-auto max-w-3xl">
            <ChatInput loading={current.loading} onSend={handleSend} />
          </div>
        </div>
      </main>
    </div>
  );
}

export default App;
