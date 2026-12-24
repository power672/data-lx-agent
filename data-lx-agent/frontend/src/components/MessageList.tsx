// MessageList：多轮对话流（用户气泡 + AI 回复）

import type { ClarifyPayload, Message, QueryState, StepStatus } from '../types';
import { SqlBlock } from './SqlBlock';
import { ChartPanel } from './ChartPanel';

const DOT_COLOR: Record<StepStatus, string> = {
  running: 'bg-blue-500',
  success: 'bg-green-500',
  error: 'bg-red-500',
};

/**
 * 反问提示条（clarify 帧）。
 *
 * 刻意不是红框、不带「错误：」前缀：clarify 的语义是「需要你再说明一下」，
 * 不是失败。后端两组文案本身就是完整问句，可直接展示：
 *   「你的权限看不到「销售额、毛利」，要看销售额吗？」
 *   「数据库里 2026-11 没有数据，当前有数据的时间范围是 …，请换一个范围内的对比时间。」
 * 用 indigo（与用户气泡同色系）而不是 red，是让它在视觉上归到「助手在说话」一侧。
 */
function ClarifyNotice({ clarify }: { clarify: ClarifyPayload }) {
  return (
    <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">
      <p>{clarify.message}</p>
      {clarify.dropped.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-indigo-500">已剔除的指标</span>
          {clarify.dropped.map((d) => (
            <span
              key={d}
              className="rounded-md bg-indigo-100 px-1.5 py-0.5 text-xs font-medium text-indigo-700"
            >
              {d}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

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
      {state.clarify && <ClarifyNotice clarify={state.clarify} />}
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
