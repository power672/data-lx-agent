// useSSE Hook：封装 SSE 流式查询 + thread_id 会话管理 + 多轮消息累积
// 遵循 openspec/specs/sse-protocol.md 四字段契约

import { useCallback, useRef, useState } from 'react';
import { apiFetch } from '../lib/apiFetch';
import { getThreadId, setThreadId as persistThreadId } from '../lib/session';
import type { Message, QueryState, SSEChunk, StepItem } from '../types';

// 用相对路径 /api，经 vite dev server 代理到后端 8000
const API_URL = '/api/query';

const INITIAL_STATE: QueryState = {
  steps: [],
  sql: null,
  result: null,
  error: null,
  loading: false,
};

// 纯函数：应用单个 SSE chunk 到 state（四字段互斥）
function applyChunk(state: QueryState, data: SSEChunk): QueryState {
  if ('stage' in data) {
    const steps: StepItem[] = state.steps.map((s) => ({ ...s, status: 'success' }));
    steps.push({ text: data.stage, status: 'running' });
    return { ...state, steps };
  }
  if ('sql' in data) return { ...state, sql: data.sql };
  if ('result' in data) {
    const steps: StepItem[] = state.steps.map((s) => ({ ...s, status: 'success' }));
    return { ...state, result: data.result, steps, loading: false };
  }
  if ('error' in data) {
    const steps: StepItem[] = state.steps.map((s) => ({ ...s, status: 'error' }));
    return { ...state, error: data.error, steps, loading: false };
  }
  return state;
}

export function useSSE() {
  // thread_id：会话标识，启动时从 localStorage 恢复（约束 S5），会话期间不变
  const threadIdRef = useRef<string>(getThreadId());
  const [threadId, setThreadId] = useState<string>(threadIdRef.current);
  // 防止重复发送
  const loadingRef = useRef<boolean>(false);
  // 进行中请求的 AbortController（切换会话时中止）
  const abortControllerRef = useRef<AbortController | null>(null);
  // current：正在进行的查询（实时进度），查询结束即清空
  const [current, setCurrent] = useState<QueryState>(INITIAL_STATE);
  // messages：已完成的对话轮次（聊天流）
  const [messages, setMessages] = useState<Message[]>([]);

  const send = useCallback(async (query: string) => {
    const trimmed = query.trim();
    if (!trimmed || loadingRef.current) return;

    loadingRef.current = true;
    abortControllerRef.current = new AbortController();
    let snapshot: QueryState = { ...INITIAL_STATE, loading: true };
    setCurrent(snapshot);

    const consumeBlock = (block: string) => {
      for (const line of block.split('\n')) {
        const t = line.trim();
        if (!t.startsWith('data:')) continue; // 忽略 : ping 心跳
        const jsonStr = t.slice(5).trim();
        if (!jsonStr) continue;
        try {
          snapshot = applyChunk(snapshot, JSON.parse(jsonStr) as SSEChunk);
          setCurrent(snapshot);
        } catch {
          /* 忽略解析失败的块 */
        }
      }
    };

    try {
      // 用 apiFetch 而非 fetch：本请求需要 Authorization（M1b-3 起 /api/query 也校验身份）。
      // 实现本来就是 fetch + ReadableStream 读流，不是 EventSource，
      // 所以只换外层调用即可，下面的读流逻辑一行不用动——
      // EventSource 不支持自定义 header，若当初用的是它就必须整段重写。
      const response = await apiFetch(API_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: trimmed, thread_id: threadIdRef.current }),
        signal: abortControllerRef.current.signal,
      });
      if (!response.ok || !response.body) {
        throw new Error(`HTTP ${response.status} ${response.statusText}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        // SSE 事件以空行 \n\n 分隔
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';
        for (const block of events) {
          if (block.trim()) consumeBlock(block);
        }
      }
      if (buffer.trim()) consumeBlock(buffer);
    } catch (e) {
      if ((e as Error).name === 'AbortError') {
        // 中止：不追加消息、不写 error，只重置 current
        setCurrent(INITIAL_STATE);
        return;
      }
      const msg = e instanceof Error ? e.message : String(e);
      snapshot = {
        ...snapshot,
        error: msg,
        loading: false,
        steps: snapshot.steps.map((s) => ({ ...s, status: 'error' as const })),
      };
      setCurrent(snapshot);
    } finally {
      loadingRef.current = false;
      abortControllerRef.current = null;
    }

    // 本轮完成，记录到消息列表（聊天流）
    const finalState: QueryState = { ...snapshot, loading: false };
    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), query: trimmed, state: finalState },
    ]);
    // 重置 current（供下一次输入）
    setCurrent(INITIAL_STATE);
  }, []);

  // 新建会话：生成新 id，写回 localStorage，清空消息
  const newThread = useCallback(() => {
    const id = crypto.randomUUID();
    persistThreadId(id);
    threadIdRef.current = id;
    setThreadId(id);
    setCurrent(INITIAL_STATE);
    setMessages([]);
  }, []);

  // 切换会话：写回 localStorage，更新 ref 与 state，清空 current
  const selectThread = useCallback((id: string) => {
    persistThreadId(id);
    threadIdRef.current = id;
    setThreadId(id);
    setCurrent(INITIAL_STATE);
  }, []);

  // 中止进行中的请求
  const abort = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    loadingRef.current = false;
    setCurrent(INITIAL_STATE);
  }, []);

  // 恢复历史消息（切换会话 / 首次加载）
  const restore = useCallback((history: Message[]) => {
    setMessages(history);
  }, []);

  return {
    threadId,
    current,
    messages,
    send,
    newThread,
    selectThread,
    abort,
    restore,
  };
}
