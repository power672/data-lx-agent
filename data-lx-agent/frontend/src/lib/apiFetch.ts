// apiFetch：带 Authorization 的 fetch 包装
//
// 背景：M1b-3 起三个会话接口与 /api/query 都要求身份，不带 token 一律 401。
// 前端没有登录页，token 只有两个来源（见 README「前端如何拿到 token」）：
//   1. 构建期注入的 VITE_DEV_TOKEN（.env.local，最简单）
//   2. 运行期 localStorage['token']（可以在控制台临时换人，便于联调）
//
// 为什么不直接用 fetch：
// 三处调用各自拼 header，漏一个就是 401，而且漏掉的那处通常是最少用的
// （删除会话），上线后才发现。收口到一个函数，漏不掉。

const TOKEN_STORAGE_KEY = 'token';

/**
 * 取当前 token；没有则返回 null。
 *
 * 用 `||` 而不是 `??`：VITE_DEV_TOKEN 在 .env.local 里写成
 * `VITE_DEV_TOKEN=`（赋值了但为空）时，值是空字符串而不是 undefined。
 * `??` 只认 null/undefined，会把空字符串当成"有效值"直接返回，
 * 于是 localStorage 里的 token 永远读不到——表现为"我明明设了 token 还是 401"。
 * `||` 把空字符串一并视为"没有"，才会正确回落到 localStorage。
 */
export function getToken(): string | null {
  return (
    import.meta.env.VITE_DEV_TOKEN || // 构建期注入，最简单
    localStorage.getItem(TOKEN_STORAGE_KEY) || // 运行期可覆盖
    null
  );
}

/**
 * 带鉴权头的 fetch。除加了 Authorization 之外，行为与 fetch 完全一致：
 * 返回原始 Response，不吞错、不解析、不改状态码。
 *
 * 保持"薄"是刻意的：调用方现有逻辑（判断 res.ok、读 body、处理 AbortError）
 * 一行都不用改，替换成本最低。
 */
export async function apiFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
): Promise<Response> {
  const token = getToken();
  const headers = new Headers(init.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const res = await fetch(input, { ...init, headers });
  if (res.status === 401) {
    // 只告警不抛错：调用方各有自己的失败处理（列表静默、SSE 走 error 帧），
    // 这里抛异常会改变既有控制流。401 最常见的原因是忘了配 .env.local。
    console.warn('[apiFetch] 401：token 缺失或失效');
  }
  return res;
}
