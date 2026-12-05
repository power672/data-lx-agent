// MessageList：多轮对话流（用户气泡 + AI 回复）

import type { Message, QueryState, StepStatus } from '../types';
import { SqlBlock } from './SqlBlock';
import { ChartPanel } from './ChartPanel';

const DOT_COLOR: Record<StepStatus, string> = {
  running: 'bg-blue-500',
  success: 'bg-green-500',
  error: 'bg-red-500',
};

function ProgressSteps({ state }: { state: QueryState }) {
  if (state.steps.length === 0) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <div className="mb-2 text-sm font-semibold text-slate-800">执行进度</div>
      <div className="flex flex-col gap-1">
        {state.steps.map((s, i) => (
          <div
            key={i}
            className="flex items-center gap-2 border-b border-dashed border-slate-100 py-1.5 text-sm transition-all duration-300 last:border-b-0"
          >
            <span
              className={`h-2 w-2 shrink-0 rounded-full ${DOT_COLOR[s.status]} ${
                s.status === 'running' ? 'animate-pulse' : ''
              }`}
            />
            <span
              className={
                s.status === 'running'
                  ? 'font-semibold text-blue-600'
                  : s.status === 'error'
                    ? 'text-red-600'
                    : 'text-slate-700'
              }
            >
              {s.text}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function AIReplay({ state }: { state: QueryState }) {
  return (
    <div className="flex flex-col gap-3">
      {state.error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          错误：{state.error}
        </div>
      )}
      <ProgressSteps state={state} />
      <SqlBlock sql={state.sql} />
      {state.result && <ChartPanel result={state.result} />}
    </div>
  );
}

function MessageItem({ message }: { message: Message }) {
  return (
    <div className="flex flex-col gap-3">
      {/* 用户气泡（右对齐） */}
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-indigo-600 px-4 py-2.5 text-sm text-white shadow-md transition hover:shadow-lg">
          {message.query}
        </div>
      </div>
      {/* AI 回复（左对齐） */}
      <div className="flex justify-start">
        <div className="w-full">
          <AIReplay state={message.state} />
        </div>
      </div>
    </div>
  );
}

export function MessageList({
  messages,
  current,
}: {
  messages: Message[];
  current: QueryState;
}) {
  if (messages.length === 0 && !current.loading) {
    return (
      <div className="flex h-full flex-col items-center justify-center text-center">
        <div className="text-4xl">📊</div>
        <p className="mt-3 text-sm text-slate-400">开始提问吧，比如：</p>
        <p className="mt-1 text-sm font-medium text-slate-500">
          华东区2025年的销售额是多少？
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {messages.map((m) => (
        <MessageItem key={m.id} message={m} />
      ))}
      {/* 正在查询：实时进度 */}
      {current.loading && (
        <div className="flex flex-col gap-3">
          <div className="flex justify-start">
            <AIReplay state={current} />
          </div>
        </div>
      )}
    </div>
  );
}
