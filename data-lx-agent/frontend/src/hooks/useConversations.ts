// useConversations：会话列表的拉取 / 加载 / 删除
// 对接后端 /api/conversations 三个 REST 端点

import { useCallback, useState } from 'react';
import { apiFetch } from '../lib/apiFetch';
import type { ConversationSummary, TurnDTO } from '../types';

export function useConversations() {
  const [list, setList] = useState<ConversationSummary[]>([]);

  const refresh = useCallback(async () => {
    try {
      const res = await apiFetch('/api/conversations');
      if (!res.ok) return;
      const data = (await res.json()) as ConversationSummary[];
      setList(data);
    } catch {
      /* 列表拉取失败不阻塞主流程 */
    }
  }, []);

  const load = useCallback(async (threadId: string): Promise<TurnDTO[]> => {
    try {
      const res = await apiFetch(`/api/conversations/${threadId}`);
      if (!res.ok) return [];
      const data = await res.json();
      return (data.turns ?? []) as TurnDTO[];
    } catch {
      return [];
    }
  }, []);

  const remove = useCallback(
    async (threadId: string) => {
      try {
        await apiFetch(`/api/conversations/${threadId}`, { method: 'DELETE' });
      } catch {
        /* 删除失败忽略 */
      }
      await refresh();
    },
    [refresh],
  );

  return { list, refresh, load, remove };
}
