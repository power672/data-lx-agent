// SSE 前端解析契约测试（4 条，纯函数，不渲染组件）
//
// 为什么测这两个纯函数而不测 hook：
//   applyChunk / consumeBlock 都是「值进值出、无 hook 无 IO」，
//   一条断言即可观测。改成 renderHook + mock ReadableStream 造流，
//   成本会从「4 行断言」变成「造流 + 等异步 + 断言 setState」，且更难定位失败。
//
// 为什么不开 globals（显式 import vitest）：
//   tsconfig.app.json 的 types 只有 ["vite/client"]，开 globals 就要改 tsconfig，
//   而改 tsconfig 会波及生产代码的类型环境。显式 import 是零成本的。

import { describe, expect, it } from 'vitest';
import { applyChunk, consumeBlock } from './hooks/useSSE';
import type { QueryState, SSEChunk } from './types';

const IDLE: QueryState = {
  steps: [],
  sql: null,
  result: null,
  error: null,
  clarify: null,
  loading: true,
};

describe('SSE 前端解析契约', () => {
  // ① 违约项：sse-protocol/spec.md:62 要求 clarify「忽略该帧，退化为纯文本展示 error 或提示」，
  //    即**必须让用户看见**。修复前 applyChunk 落到末尾 return state，clarify 被静默吃掉，
  //    表现为「进度条走完、一句话都没有、刷新后历史也是空白」。
  it('① clarify 帧不得丢失（spec.md:62 要求退化为提示，不是静默丢弃）', () => {
    const payload = {
      message: '你的权限看不到「销售额、毛利」，要看销售额吗？',
      dropped: ['销售额', '毛利'],
    };
    const next = applyChunk({ ...IDLE, steps: [{ text: '按需过滤指标', status: 'running' }] }, {
      clarify: payload,
    });

    expect(next.clarify).not.toBeNull();
    expect(next.clarify?.message).toBe(payload.message);
    expect(next.clarify?.dropped).toEqual(['销售额', '毛利']);
    // 反问不是错误：不得写 error，也不得把 steps 涂成 error
    expect(next.error).toBeNull();
    expect(next.steps.every((s) => s.status !== 'error')).toBe(true);
    // 反问是终止帧之一（spec.md:117 终止帧不变式），loading 必须停
    expect(next.loading).toBe(false);
  });

  // ② 对照组：scope_notice 的「忽略」是基线明确允许的（spec.md:61
  //    「忽略该帧，不显示提示，不中断渲染」）。所以这里断言的不是"被处理"，
  //    而是"被忽略且不中断"——连续两帧，第二帧（result）必须照常到达。
  it('② scope_notice 被忽略但不中断渲染（后续 result 仍到达）', () => {
    const withNotice = applyChunk(IDLE, {
      scope_notice: { trimmed: ['cost'], reason: '列敏感级别不在身份允许集合内' },
    });

    // 忽略 = 原样返回同一个对象，不改任何字段（尤其不改 loading / steps）
    expect(withNotice).toBe(IDLE);

    const rows = [{ area: '华东', sales: 100 }];
    const after = applyChunk(withNotice, { result: rows });
    expect(after.result).toEqual(rows);
    expect(after.loading).toBe(false);
  });

  // ③ 心跳是 `: ping` 注释行（冒号开头），客户端必须忽略（spec.md:18/23）。
  //    consumeBlock 的判据是「不以 data: 开头就跳过」，这条钉住它。
  it('③ 心跳行被跳过（: ping 不产生帧）', () => {
    expect(consumeBlock(': ping')).toBeNull();
    expect(consumeBlock(': ping\n')).toBeNull();
    // 混合块：心跳 + 真实帧，真实帧仍要取到
    expect(consumeBlock(': ping\ndata: {"stage":"生成SQL"}')).toEqual({ stage: '生成SQL' });
  });

  // ④ 未登记字段必须被忽略、且不报错（spec.md:92/94「对未登记字段一律忽略，
  //    不得因未知字段报错或中断渲染」）。
  //    这里刻意分成两层断言：解析层原样交出（不替后端做白名单），
  //    分派层兜底忽略（return state）。两层任一改为抛错，这条就红。
  it('④ 未登记字段被忽略、不抛错、state 不变', () => {
    const unknown = consumeBlock('data: {"foo":1}');
    expect(unknown).toEqual({ foo: 1 });

    const state = { ...IDLE };
    const after = applyChunk(state, unknown as unknown as SSEChunk);
    expect(after).toBe(state);
    expect(after.error).toBeNull();
  });
});
