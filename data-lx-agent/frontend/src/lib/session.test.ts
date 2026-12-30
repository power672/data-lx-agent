// 前端契约 · localStorage 键测试（conversation-storage/spec.md:96-104）
//
// 需求：前端契约 SHALL 用固定 localStorage 键 `dwx_thread_id` 保存会话标识。
// 这里测的是 `src/lib/session.ts` 的两个纯函数（getThreadId / setThreadId）。
//
// 为什么 stub localStorage 而不是用 jsdom：
//   本文件刻意留在 node 环境（与 sse.test.ts 同）。这两条函数只碰
//   `localStorage.getItem/setItem` 与 `crypto.randomUUID`，用 `vi.stubGlobal`
//   造两个替身就够，不必起 DOM；而且 node 环境更慢失败（少一层渲染）。
//   `crypto.randomUUID` 在 node 22 已内建，不需要 stub（但要断言被调用次数）。
//
// ⚠️ 断言的是「键名恰为 dwx_thread_id」——把 session.ts 的 KEY 改一个字符，
//   这组必须红（否则「用固定键」这半条需求等于没测）。

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getThreadId, setThreadId } from './session';

class FakeStorage {
  private map = new Map<string, string>();
  getItem(key: string): string | null {
    return this.map.has(key) ? (this.map.get(key) as string) : null;
  }
  setItem(key: string, value: string): void {
    this.map.set(key, value);
  }
  removeItem(key: string): void {
    this.map.delete(key);
  }
  clear(): void {
    this.map.clear();
  }
}

describe('会话标识的 localStorage 键（前端契约）', () => {
  let store: FakeStorage;

  beforeEach(() => {
    store = new FakeStorage();
    vi.stubGlobal('localStorage', store);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('① 无键时生成并写入，键名恰为 dwx_thread_id', () => {
    const id = getThreadId();
    expect(typeof id).toBe('string');
    expect(id.length).toBeGreaterThan(0);
    expect(store.getItem('dwx_thread_id')).toBe(id);
    // 反面：别的键名不得出现（例如写错成 thread_id / dwx_threadId）
    expect(store.getItem('thread_id')).toBeNull();
    expect(store.getItem('dwx_threadId')).toBeNull();
  });

  it('② 已有键 T1 时返回 T1，且不覆盖写、不再调 randomUUID', () => {
    store.setItem('dwx_thread_id', 'T1');
    const spy = vi.spyOn(crypto, 'randomUUID');
    const got = getThreadId();
    expect(got).toBe('T1');
    expect(store.getItem('dwx_thread_id')).toBe('T1');
    // 关键：不得用新 uuid 覆盖已有的 T1（刷新后 thread_id 不变 = 约束 S5）
    expect(spy).not.toHaveBeenCalled();
    spy.mockRestore();
  });

  it('③ setThreadId 把值写到 dwx_thread_id 键', () => {
    setThreadId('T2');
    expect(store.getItem('dwx_thread_id')).toBe('T2');
    expect(store.getItem('thread_id')).toBeNull();
  });

  it('④ 两次 getThreadId 返回同一个（同一份 storage 下幂等）', () => {
    const a = getThreadId();
    const b = getThreadId();
    expect(a).toBe(b);
    expect(store.getItem('dwx_thread_id')).toBe(a);
  });
});
