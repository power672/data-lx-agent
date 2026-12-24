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
  clarify: null,
  loading: false,
};

/**
 * 从一个 SSE 事件块里取出帧。
 *
 * 规则（sse-protocol/spec.md「前端解析契约」）：
 * - 跳过不以 `data:` 开头的行 —— 心跳是 `: ping` 注释行，冒号开头，客户端必须忽略
 * - `data:` 后面为空则跳过
 * - JSON.parse 失败返回 null（忽略该块，不中断渲染）
 * - 不做字段白名单：未登记字段照原样返回，由 applyChunk 兜底忽略
 *   （spec.md:92「对未登记字段一律忽略，不得因未知字段报错或中断渲染」）
 *
 * 提成模块级导出函数的理由：「心跳被忽略」「未知字段被忽略」这两条契约
 * 此前只能靠读代码确认，没有任何测试能直接观测。它是纯函数（字符串进、
 * 值出，无 hook 无 IO），导出后可以裸测，不必 mock ReadableStream 造流。
 */
export function consumeBlock(block: string): SSEChunk | null {
  for (const line of block.split('\n')) {
    const t = line.trim();
    if (!t.startsWith('data:')) continue;
    const jsonStr = t.slice(5).trim();
    if (!jsonStr) continue;
    try {
      return JSON.parse(jsonStr) as SSEChunk;
    } catch {
      /* 忽略解析失败的块 */
    }
  }
  return null;
}

/**
 * 纯函数：应用单个 SSE chunk 到 state（字段互斥）。
 *
 * 导出是为了测试：它吃 state + data、无 hook 无 IO，导出后一条断言就能测；
 * 不导出则只能 renderHook + mock ReadableStream 造流，成本反而高得多。
 */
export function applyChunk(state: QueryState, data: SSEChunk): QueryState {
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
  // clarify：反问不是错误。spec.md:62 要求「忽略该帧，退化为纯文本展示 error 或提示」——
  // 「忽略」指不当作四字段渲染，「退化」指必须让用户看见，二者不能只做前半。
  // 刻意不写 state.error：MessageList 会把 error 渲染成红框 +「错误：」前缀，
  // 且上面的 error 分支会把所有 steps 涂成 'error'，等于把一个正常的反问
  // 说成「整条链路失败」。它是终止帧之一（spec.md:117），故停 loading。
  if ('clarify' in data) {
    return { ...state, clarify: data.clarify, loading: false };
  }
  // scope_notice：spec.md:61「忽略该帧，不显示提示，不中断渲染」——
  // 这里的忽略是基线**允许**的合法忽略（与 clarify 的「必须退化」不同）。
  // 显式写出来而不是靠末尾兜底，是为了让「这两个扩展字段处置不同」在代码里可读。
  if ('scope_notice' in data) return state;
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

    const consume = (block: string) => {
      const chunk = consumeBlock(block);
      if (chunk === null) return;
      snapshot = applyChunk(snapshot, chunk);
      setCurrent(snapshot);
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
          if (block.trim()) consume(block);
        }
      }
      if (buffer.trim()) consume(buffer);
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

  // 新建会话：先生成新 id，再中止可能仍在进行中的请求
  //
  // 【为什么必须先 abort】newThread 会 setMessages([])，而在飞的 send
  // 在流结束后执行 setMessages(prev => [...prev, 本轮])。
  // 不 abort 的话，那次追加会落到**清空后的**列表上——
  // 新会话里凭空冒出一条属于旧会话的回答（刷新即消失，但当时确实是错的）。
  //
  // 基线的原话是「切换会话前先 abort」，没写「新建」；但两者是同一条不变式
  // （换会话 = 不能有旧请求在跑）的两个入口，属于实现加固，不涉及基线变更。
  const newThread = useCallback(() => {
    abortControllerRef.current?.abort();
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
