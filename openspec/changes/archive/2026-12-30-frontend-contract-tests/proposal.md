# 补 `conversation-storage#前端契约` 的测试：UNMAPPED → MAPPED（三态 55/23/0）

## Why

`openspec/specs/conversation-storage/spec.md:96-104` 的 Requirement「前端契约」要求：

> 前端契约 SHALL 用固定 localStorage 键保存会话标识，并在切换前中止进行中的请求。
> - localStorage 键：`dwx_thread_id`
> - 刷新恢复、切换会话前先 abort 进行中的请求
>
> #### Scenario: 切换会话先 abort
> - WHEN 用户切换到另一个会话
> - THEN 先 abort 进行中的请求，再用 `dwx_thread_id` 恢复目标会话

这条 Requirement 的**实现是有的**（`frontend/src/lib/session.ts` 的 `KEY = 'dwx_thread_id'`、
`frontend/src/App.tsx` 的 `handleSelect` 先 `abort()` 再 `selectThread(id)` + `load(id)`、
`useSSE.ts` 的 `newThread` 先 abort），但**测试是零**：

- 12-24 的 `frontend-sse-test` 只留下 `src/sse.test.ts` 4 条（测 `applyChunk` 纯函数）；
  `session.ts`、`handleSelect` 的 abort 顺序**没有任何测试**；
- 它一直记在 `spec_verifiers.yaml` 的 **UNMAPPED**（全表 78 条里唯一一条），
  是 B 档 8 条的最后一条真欠账；
- 「要建前端测试框架（1 天）」是旧口径。2026-12-30 核实：**框架已有**
  （`vitest ^5.1.2`，`npm run test` 4 passed），缺的是 ① jsdom 环境
  ② Scenario（abort 顺序 / `dwx_thread_id` 恢复）的行为测试
  ③ 判据类型 —— ③ 已由 `script-exit-zero-check`（12-30）新增 `script_exit_zero` 就绪。

所以本变更补 ①②，并登记 ③：**三态 54/23/1/78 → 55/23/0/78**（UNMAPPED 归零）。

## What Changes

### 一、纯函数测试 `frontend/src/lib/session.test.ts`（node 环境，4 条）

- `vi.stubGlobal('localStorage', FakeStorage)`（`class FakeStorage` 内存 Map 实现
  `getItem/setItem/removeItem/clear`），`afterEach` `vi.unstubAllGlobals()`
- ① 无键 → `getThreadId()` 生成并写入，**键名恰为 `dwx_thread_id`**
  （同时断言 `thread_id` / `dwx_threadId` 为 null，防键名拼错）
- ② 已有键 `T1` → `getThreadId()` 返回 `T1`，且**不覆盖写**
  （`vi.spyOn(crypto, 'randomUUID')` 未被调用）
- ③ `setThreadId('T2')` → `localStorage.getItem('dwx_thread_id') === 'T2'`
- ④ 两次 `getThreadId()` 返回同一个（幂等）

### 二、Scenario 测试 `frontend/src/App.test.tsx`（jsdom，3 条）

- **装 `jsdom ^31.3.0` + `@testing-library/react ^16.3.3`**（devDependencies；
  `package-lock.json` 随之更新）
- 文件首行 `// @vitest-environment jsdom` —— **per-file**，不动全局 `node`
  （纯函数测试仍留在 node，更轻）
- `vite.config.ts` 的 `test.include`：`['src/**/*.test.ts']` → `['src/**/*.test.{ts,tsx}']`
- mock `fetch`（`vi.stubGlobal('fetch', vi.fn(...))`）：`/api/conversations` 返回
  两条 summary（T1「旧会话」/ T2「目标会话」）；`/api/conversations/T1` 返回 1 条 turn；
  `/api/conversations/T2` 返回 1 条 turn（并记录 `fetch:/api/conversations/T2`）；
  `/api/query` 返回**永挂 Promise**（监听 `init.signal` 的 `abort` 事件 → reject AbortError）
- 用 `vi.spyOn` 记录**事件顺序** `order: string[]`：
  - `AbortController.prototype.abort` → `order.push('abort')`（再调原生 abort）
  - `Storage.prototype.setItem` → `order.push('setItem:<key>=<value>')`（再调原生 setItem）
  - 目标会话 fetch 与 query fetch 各自 push `fetch:...`
- 断言 Scenario（**真实事件顺序**，不是读源码正则）：
  1. 「切到另一会话：先 abort，再写 `dwx_thread_id`，再加载目标会话并恢复其 turns」——
     `render(<App/>)` → 找到「目标会话」→ 输入问题 + 点「发送」→ 等 `order` 含
     `fetch:/api/query`（send 在飞）→ 清空 order → 点「目标会话」→ 等
     「目标会话的第一轮」渲染出来 → 断言 `abort` 存在、
     `order.indexOf('setItem:dwx_thread_id=T2') > abortAt`、
     `order.indexOf('fetch:/api/conversations/T2') > setItemAt`、`abort` 恰 1 次
  2. 「恢复目标会话后 localStorage 的 `dwx_thread_id` 是目标 id」
  3. 「新建会话也是先 abort」（`+ 新建会话` → `newThread` 先 abort 再生成新 id；
     spec 文字外，同属这条不变式）

### 三、登记映射 `openspec/spec_verifiers.yaml`

`conversation-storage#前端契约`（UNMAPPED）→

```yaml
"conversation-storage#前端契约":
  check: script_exit_zero
  cmd: [node, node_modules/vitest/vitest.mjs, run]
  cwd: data-lx-agent/frontend
  timeout_s: 180
  note: >-
    覆盖 2 条正文 bullet（`dwx_thread_id` 键 / 刷新恢复）+ Scenario「切换会话先 abort」。
    ...
  owner: 前端负责人
```

⚠️ **命令为什么不是 `[npm, run, test]`**：Windows 上 `npm` 是 `npm.cmd`（批处理），
`subprocess.run(['npm', ...])` 不带 shell 时抛 `FileNotFoundError: [WinError 2]`（实测）；
`[node, node_modules/vitest/vitest.mjs, run]` 实测可跑（exit 0），且与 `npm run test`
等价（`package.json` 的 `"test": "vitest run"`）。

同时更新 `conversation-storage` 段注释（「前端契约」那条从「UNMAPPED，刻意不补」
改成「已补测登记 MAPPED」）。

## What Does Not Change

- **不改任何业务代码**（`App.tsx` / `useSSE.ts` / `session.ts` 零改动；
  反证的临时改动已恢复，`git diff` 为空）
- 不改基线（`skip_specs: true`，无 delta）
- 不改 `pytest` 条数（前端测试不改 pytest 收集数，AGENTS.md 的「守卫单测（430 条）」**不动**）
- 不归档、不改归档数（82）与「最近三条」
- 不扩充判定边界：jsdom 不是真浏览器，不证明像素级渲染；判据只覆盖
  「切会话前先 abort / 键名恰为 `dwx_thread_id` / 刷新恢复」

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `npm run test`（= `node node_modules/vitest/vitest.mjs run`） | **3 文件 11 passed**（原 4 + 新 4 + 新 3） |
| 2 | 反证 ①：删 `App.tsx` `handleSelect` 的 `abort();` → 重跑 App.test | 1 failed（`expected -1 to be greater than or equal to 0`），其余 2 条仍过；恢复后 11 passed |
| 3 | 反证 ②：`session.ts` 的 `KEY = 'dwx_thread_id'` → `'dwx_threadId'` → 重跑 session.test | **4 failed (4)**；恢复后 11 passed |
| 4 | `node node_modules/typescript/bin/tsc -b` | rc 0 |
| 5 | `check_evidence --specs` | **55 / 23 / 0 / 78**，BROKEN 0，PASS |
| 6 | `pytest tests/ -q` | 仍 **430 passed**（前端测试不改 pytest 数） |
| 7 | `check_contracts.py` 八条 + `--self-test` | 全 PASS（三态副本 3 处 = 55/23/0） |
| 8 | `openspec validate frontend-contract-tests --strict` | valid（INFO skip_specs） |
