// 共享类型定义

export type StepStatus = 'running' | 'success' | 'error';

export interface StepItem {
  text: string;
  status: StepStatus;
}

export interface QueryState {
  steps: StepItem[];
  sql: string | null;
  result: Record<string, unknown>[] | null;
  error: string | null;
  loading: boolean;
}

export interface Message {
  id: string;
  query: string;
  state: QueryState;
}

// SSE 四字段契约（遵循 openspec/specs/sse-protocol.md）
export type SSEChunk =
  | { stage: string }
  | { sql: string }
  | { result: Record<string, unknown>[] }
  | { error: string };

// 会话 REST API 结构（/api/conversations）
export interface ConversationSummary {
  thread_id: string;
  title: string;
  turn_count: number;
  updated_at: string;
}

export interface TurnDTO {
  turn_no: number;
  query: string;
  sql: string | null;
  result: Record<string, unknown>[] | null;
  error: string | null;
  created_at: string;
}
