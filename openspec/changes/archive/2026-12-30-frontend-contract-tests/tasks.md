# 任务清单

## 一、纯函数测试 `frontend/src/lib/session.test.ts`（node 环境，4 条）

- [x] `class FakeStorage`（内存 Map 实现 getItem/setItem/removeItem/clear）
- [x] `beforeEach` `vi.stubGlobal('localStorage', store)`；`afterEach` `vi.unstubAllGlobals()`
- [x] ① 无键 → `getThreadId()` 生成并写入，键名恰为 `dwx_thread_id`（`thread_id` / `dwx_threadId` 为 null 反证不拼错）
- [x] ② 已有键 `T1` → 返回 `T1` 且不覆盖写（`vi.spyOn(crypto, 'randomUUID')` 未被调用，`spy.mockRestore()`）
- [x] ③ `setThreadId('T2')` → `localStorage.getItem('dwx_thread_id') === 'T2'`
- [x] ④ 两次 `getThreadId()` 返回同一个（幂等）

## 二、Scenario 测试 `frontend/src/App.test.tsx`（jsdom，3 条）

- [x] 装 devDependencies：`jsdom ^31.3.0`、`@testing-library/react ^16.3.3`（`package.json` / `package-lock.json`）
- [x] 文件首行 `// @vitest-environment jsdom`（per-file，不动全局 `node`）
- [x] `vite.config.ts`：`test.include` → `['src/**/*.test.{ts,tsx}']`；注释说明「Scenario 用文件头单独切环境」
- [x] mock `fetch`（不发真请求）：`/api/conversations` → 两条 summary；`/api/conversations/T1`、
      `/api/conversations/T2` → 各 1 条 turn；`/api/query` → 永挂 Promise（监听 `init.signal` abort）
- [x] 事件顺序记录 `order: string[]`：`AbortController.prototype.abort`（`realAbort.call(this)`）、
      `Storage.prototype.setItem`（`realSetItem.call(this, key, value)`）、`fetch:/api/query`、
      `fetch:/api/conversations/T2`
- [x] ① 「切到另一会话：先 abort，再写 `dwx_thread_id`，再加载目标会话并恢复其 turns」——
      断言 `abortAt >= 0`、`setItemAt > abortAt`、`fetchAt > setItemAt`、`abort` 恰 1 次、
      `restore` 由渲染出「目标会话的第一轮」验证
- [x] ② 「恢复目标会话后 localStorage 的 `dwx_thread_id` 是目标 id」
- [x] ③ 「新建会话也是先 abort」（`+ 新建会话` → `newThread` 先 abort 再生成新 id）
- [x] `afterEach`：`cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals();`

## 三、登记映射 `openspec/spec_verifiers.yaml`

- [x] `conversation-storage#前端契约` 由 UNMAPPED 改 `check: script_exit_zero`、
      `cmd: [node, node_modules/vitest/vitest.mjs, run]`、`cwd: data-lx-agent/frontend`、
      `timeout_s: 180`、`note`（覆盖 2 条 bullet + Scenario；为什么不用 npm；实跑数字；覆盖边界；反证）、
      `owner: 前端负责人`
- [x] 段注释更新：「前端契约」补测了、B 档清零

## 四、反证（贴输出，改完已恢复）

- [x] ① 删 `App.tsx` `handleSelect` 的 `abort();` → `App.test.tsx` 1 failed
      （`expected -1 to be greater than or equal to 0`），另 2 条仍过；恢复后 11 passed
- [x] ② `session.ts` 的 `KEY = 'dwx_thread_id'` → `'dwx_threadId'` → `session.test.ts` **4 failed (4)**；
      恢复后 11 passed
- [x] 恢复核对：`git diff -- frontend/src/App.tsx frontend/src/lib/session.ts frontend/src/hooks/useSSE.ts` 为空

## 五、文档同步

- [x] `roadmap/11` 三态副本 3 处 → **55 / 23 / 0 / 78**
      （`:135` 整行 4 数 + 引用块 `MAPPED **55** /` 与 `` `no_machine_check` **23** / UNMAPPED **0** ``）
- [x] `roadmap/11:135` 叙述：`frontend-contract-tests` 一句 + 55 条有机械判据 + 0 条 UNMAPPED
- [x] `roadmap/11` 引用块补 `frontend-contract-tests` 说明
- [x] `roadmap/11` B 档行：「余下 1 条」→ 0、四格全部改写为完成态
- [x] `TEMP-work-plan.md`：T1 段「余下 1 条 `#前端契约`」→ 完成；
      剩余顺序第 1 项标 ✅ 完成；计数核对段对应改
- [x] `AGENTS.md` 单测条数 **不动**（仍 430；前端测试不改 pytest 数）

## 六、验收

- [x] `npm run test`（`node node_modules/vitest/vitest.mjs run`）→ **Test Files 3 passed (3), Tests 11 passed (11)**
- [x] `node node_modules/typescript/bin/tsc -b` → rc 0
- [x] `check_evidence --specs` → **55 / 23 / 0 / 78**，BROKEN 0，PASS
- [x] `pytest tests/ -q` → **430 passed**
- [x] `check_contracts.py` 八条 → 全 PASS
- [x] `check_contracts.py --self-test` → PASS
- [x] `openspec validate frontend-contract-tests --strict` → valid（INFO skip_specs）
