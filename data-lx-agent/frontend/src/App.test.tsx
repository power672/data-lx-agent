// @vitest-environment jsdom

// 前端契约 · Scenario「切换会话先 abort」测试（conversation-storage/spec.md:96-104）
//
// 这一条是整条需求里**唯一有可判定 outcome 的行为**：
//   Scenario: 切换会话先 abort
//   WHEN 用户切换到另一个会话
//   THEN 先 abort 进行中的请求，再用 `dwx_thread_id` 恢复目标会话
//
// ⚠️ 为什么不「读源码正则找 abort 在 selectThread 之前」：
//   那是静态文本匹配，删掉 `abort()` 之外任何改动都能骗过它，也不证明
//   运行期真的按这个顺序发生。下面用事件顺序数组观测**真实调用序**：
//   abort() → localStorage.setItem('dwx_thread_id', 目标) → fetch(目标会话) → restore。
//
// 环境：本文件单独启用 jsdom（per-file 注释），不动 vite.config 的全局 node 环境——
// sse.test.ts 与 lib/session.test.ts 都是纯函数测试，留在 node 更轻。
// 依赖：jsdom（devDependency）+ @testing-library/react（devDependency）。

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from './App';

const T1 = 'T1';
const T2 = 'T2';

type Turn = {
  turn_no: number;
  query: string;
  sql: string | null;
  result: null;
  error: string | null;
  clarify: null;
  created_at: string;
};

function turn(query: string, turnNo = 1): Turn {
  return {
    turn_no: turnNo,
    query,
    sql: null,
    result: null,
    error: null,
    clarify: null,
    created_at: '2026-12-30T00:00:00',
  };
}

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('前端契约 · 切换会话先 abort（Scenario）', () => {
  let order: string[];
  let abortSpy: ReturnType<typeof vi.spyOn>;
  // spyOn 之前在原型上抓住原始 setItem，供 mock 里照常写入
  const realSetItem = Storage.prototype.setItem;

  beforeEach(() => {
    order = [];
    localStorage.clear();

    // 观测真实调用顺序的三处：
    //   ① AbortController.prototype.abort（「abort 进行中的请求」）
    //   ② Storage.prototype.setItem（「用 dwx_thread_id 恢复目标会话」的写入）
    //   ③ global fetch（目标会话的加载请求）
    // 先抓住原生 abort，mock 里照常执行它（让 signal 真进入 aborted、触发 abort 事件），
    // 否则在飞的 fetch 不会以 AbortError 收尾，会留下悬挂的 promise。
    const realAbort = AbortController.prototype.abort;
    abortSpy = vi.spyOn(AbortController.prototype, 'abort').mockImplementation(function (
      this: AbortController,
    ) {
      order.push('abort');
      realAbort.call(this);
    });

    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (
      this: Storage,
      key: string,
      value: string,
    ) {
      order.push(`setItem:${key}=${value}`);
      // 照常写入：后面还要 getItem('dwx_thread_id') 验证目标 id 已落地
      realSetItem.call(this, key, value);
    });

    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === '/api/conversations') {
          return Promise.resolve(
            jsonResponse([
              { thread_id: T1, title: '旧会话', turn_count: 1, updated_at: '2026-12-30T00:00:00' },
              { thread_id: T2, title: '目标会话', turn_count: 1, updated_at: '2026-12-30T00:00:00' },
            ]),
          );
        }
        if (url === `/api/conversations/${T1}`) {
          return Promise.resolve(jsonResponse({ turns: [turn('旧会话的第一轮')] }));
        }
        if (url === `/api/conversations/${T2}`) {
          order.push(`fetch:${url}`);
          return Promise.resolve(jsonResponse({ turns: [turn('目标会话的第一轮')] }));
        }
        if (url === '/api/query') {
          order.push('fetch:/api/query');
          // 进行一次中的请求：永不 resolve，直到 signal 被 abort
          return new Promise((_resolve, reject) => {
            const signal = init?.signal;
            if (signal) {
              signal.addEventListener('abort', () => {
                reject(new DOMException('aborted', 'AbortError'));
              });
            }
          });
        }
        return Promise.resolve(jsonResponse({}));
      }),
    );
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('切到另一会话：先 abort 进行中的请求，再写 dwx_thread_id，再加载目标会话并恢复其 turns', async () => {
    render(<App />);

    // 挂载后侧边栏应出现两个会话
    await waitFor(() => {
      expect(screen.getByText('目标会话')).toBeTruthy();
    });

    // 发起一个进行中的请求（send 在飞：/api/query 挂起）
    const input = screen.getByPlaceholderText(/请输入业务问题/);
    fireEvent.change(input, { target: { value: '进行中的问题' } });
    fireEvent.click(screen.getByText('发送'));

    await waitFor(() => {
      expect(order).toContain('fetch:/api/query');
    });

    // 点侧边栏的另一个会话
    order.length = 0;
    fireEvent.click(screen.getByText('目标会话'));

    // 等目标会话的 turns 渲染出来（restore 收到目标会话的 turns）
    await waitFor(() => {
      expect(screen.getByText('目标会话的第一轮')).toBeTruthy();
    });

    const abortAt = order.indexOf('abort');
    const setItemAt = order.indexOf(`setItem:dwx_thread_id=${T2}`);
    const fetchAt = order.indexOf(`fetch:/api/conversations/${T2}`);

    expect(abortAt).toBeGreaterThanOrEqual(0); // 确实 abort 了
    expect(setItemAt).toBeGreaterThan(abortAt); // abort 在 setItem 之前
    expect(fetchAt).toBeGreaterThan(setItemAt); // setItem 在目标 fetch 之前
    // abort 恰一次（不是重复中止）
    expect(order.filter((x) => x === 'abort')).toHaveLength(1);
    expect(abortSpy).toHaveBeenCalled();
  });

  it('恢复目标会话后 localStorage 的 dwx_thread_id 是目标 id', async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByText('目标会话')).toBeTruthy());
    fireEvent.click(screen.getByText('目标会话'));
    await waitFor(() => expect(screen.getByText('目标会话的第一轮')).toBeTruthy());
    expect(localStorage.getItem('dwx_thread_id')).toBe(T2);
  });

  it('新建会话也是先 abort（同一不变式的另一入口，实现加固）', async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByText('目标会话')).toBeTruthy());

    const input = screen.getByPlaceholderText(/请输入业务问题/);
    fireEvent.change(input, { target: { value: '进行中的问题' } });
    fireEvent.click(screen.getByText('发送'));
    await waitFor(() => expect(order).toContain('fetch:/api/query'));

    order.length = 0;
    fireEvent.click(screen.getByText('+ 新建会话'));

    // newThread 先 abort 再生成新 id 写入 dwx_thread_id
    await waitFor(() => {
      expect(order).toContain('abort');
    });
    const abortAt = order.indexOf('abort');
    const setItemAt = order.findIndex((x) => x.startsWith('setItem:dwx_thread_id='));
    expect(abortAt).toBeGreaterThanOrEqual(0);
    expect(setItemAt).toBeGreaterThan(abortAt);
    // 新会话 id 不是旧 id
    expect(localStorage.getItem('dwx_thread_id')).not.toBe(T1);
  });
});
