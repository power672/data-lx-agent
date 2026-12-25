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
  /** 反问（非错误，见 sse-protocol/spec.md:62）。null 表示本轮没有反问。 */
  clarify: ClarifyPayload | null;
  loading: boolean;
}

export interface Message {
  id: string;
  query: string;
  state: QueryState;
}

/**
 * clarify 帧的载荷：后端 `_clarify_payload`（query_service.py:112-116）产出的结构。
 * message 是一句完整的反问文案（如「你的权限看不到「成本」，要看销售额吗？」），
 * 可直接展示；dropped 是被剔除的指标名，用于渲染「已剔除」标签。
 */
export interface ClarifyPayload {
  message: string;
  dropped: string[];
}

/**
 * scope_notice 帧的载荷：后端 `execute_sql.py:76-81` 产出的结构。
 * 比 sse-protocol/spec.md:61 的登记表多一个 reason 字段——按实现写，不按登记表写。
 */
export interface ScopeNoticePayload {
  trimmed: string[];
  reason: string;
}

// SSE 字段契约（遵循 openspec/specs/sse-protocol.md）
// 四个核心字段（L0，平级互斥）+ 两个已登记扩展字段（L1）
export type SSEChunk =
  | { stage: string }
  | { sql: string }
  | { result: Record<string, unknown>[] }
  | { error: string }
  | { clarify: ClarifyPayload }
  | { scope_notice: ScopeNoticePayload };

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
  /**
   * 反问轮的提问载荷（session-write-contract ③）。
   * null = 非反问轮，或迁移前写入的历史行（后端不回填）。
   */
  clarify: ClarifyPayload | null;
  created_at: string;
}
