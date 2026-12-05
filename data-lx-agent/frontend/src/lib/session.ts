// session.ts：thread_id 持久化（localStorage）
// 约束 S5：前端启动时恢复 thread_id，刷新后不变。

const KEY = 'dwx_thread_id';

export function getThreadId(): string {
  const existing = localStorage.getItem(KEY);
  if (existing) return existing;
  const id = crypto.randomUUID();
  localStorage.setItem(KEY, id);
  return id;
}

export function setThreadId(id: string): void {
  localStorage.setItem(KEY, id);
}
