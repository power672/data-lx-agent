# Tasks

> **补记说明**：本变更的代码、测试与手工验证先于档案落地（2026-12-24 18:37 ~ 18:57）。
> 每条 `[x]` 后面附的是**已经发生的事实**（实测输出、失败记录、行数），不是计划。
> 凡是事后才发现预判错了的地方，都在对应条目里直说。

## 1. 测试基建

- [x] 1.1 装 vitest（只进 devDependencies，不装 jsdom / @testing-library）
  - `npm install -D vitest` → `added 16 packages, and removed 2 packages in 9s`
  - 实装版本：`vitest/5.1.2 win32-x64 node-v22.23.4`
  - `package.json` 只多一行 `"vitest": "^5.1.2"`（自动按字母序插在 `vite` 之后）
  - **为什么不需要 jsdom**：4 条测试全测两个纯函数（`applyChunk` / `consumeBlock`），
    吃 state + data、无 hook 无 IO，一条断言即可观测
  - peer 核对：`vitest@5.1.2` 要求 `vite ^6.4.0 || ^7.0.0 || ^8.0.0`，本项目 **8.4.1** 在范围内；
    `@types/node ^22 || >=24`，本项目 **^26.6.6** 也满足。装之前先查过，不是撞运气

- [x] 1.2 `vite.config.ts` 加 `test` 段（`defineConfig` 来源换成 `vitest/config`）
  - +9 行 / -2 行，现 27 行
  - **关键细节**：`import { defineConfig } from 'vitest/config'` 而不是 `'vite'`。
    二者返回值相同，但只有前者类型里带 `test` 段；用 `vite` 的加 `test` 会类型报错，
    而 `tsc -b` 检查本文件（`tsconfig.node.json` 的 `include: ["vite.config.ts"]`）
  - `test: { environment: 'node', include: ['src/**/*.test.ts'] }`
  - `plugins` / `server.proxy` 一行未动（注释保留）

- [x] 1.3 `package.json` 加 `"test": "vitest run"`
  - 用 `vitest run` 而非 `vitest`：后者是 watch 模式，CI / 探针会挂住
  - 与既有 4 个 script（`dev` / `build` / `lint` / `preview`）并列，未改任何一个

- [x] 1.4 测试文件放 `src/` 下（与源码同受 `tsc -b` 检查）
  - `include: ["src"]` → 测试文件会被 `tsc -b` 检查。**这是刻意选的**：
    测试文件的类型错误同样是错误
  - 代价两条，写进文件头注释：`verbatimModuleSyntax` 要求 type-only import 写 `import type`；
    `noUnusedLocals` / `noUnusedParameters` 要求不留未用变量
  - **不开 `globals`**：显式 `import { describe, expect, it } from 'vitest'`。
    开 globals 要改 `tsconfig.app.json` 的 `types`（现为 `["vite/client"]`），
    那会波及全部生产代码的类型环境，为一个测试配置不值得

## 2. 导出两个纯函数（本项唯一的结构改动）

- [x] 2.1 `applyChunk` 加 `export`
  - `useSSE.ts:21` 的 `function applyChunk` → `export function applyChunk`
  - 加了 9 行 docstring 说明「导出是为了测试」及其理由
  - 函数体一行未改（分支改动在 4.1）

- [x] 2.2 `consumeBlock` 从 `send` 的内部闭包提为模块级导出函数
  - 原：`send` 内部 `const consumeBlock = (block: string) => {...}`（14 行，闭包持有 `snapshot` 与 `setCurrent`）
  - 新：模块级 `export function consumeBlock(block: string): SSEChunk | null`，
    **只做解析**（跳过非 `data:` 行 / 空 data / JSON 失败 → `null`），不碰 state
  - `send` 内部改为 6 行 `consume` 闭包：
    ```ts
    const consume = (block: string) => {
      const chunk = consumeBlock(block);
      if (chunk === null) return;
      snapshot = applyChunk(snapshot, chunk);
      setCurrent(snapshot);
    };
    ```
  - **行为等价性**：原 `try { JSON.parse } catch {忽略}` 的语义被搬进 `consumeBlock`；
    原「解析失败不中断循环」等价于现在「拿到 null 就 return 这一块」。
    差别只有一处：原来一个块里**多行 `data:` 会逐行应用**，现在只取第一帧。
    实测后端 `_sse_data` 每帧只产一行 `data:`（`return f"data: {...}\n\n"`，6 处调用点全部一致），
    所以这个差别在当前协议下不可观测。**如果将来一个块里塞多帧，这里要改回循环。**

- [x] 2.3 读流与切块逻辑一行未动
  - 仍是 `buffer.split('\n\n')` + `events.pop()` 留残块 + `decoder.decode(value, {stream:true})`
  - 只把两处 `consumeBlock(block)` 调用改成 `consume(block)`

## 3. 类型

- [x] 3.1 `types.ts` 加 `ClarifyPayload` / `ScopeNoticePayload` 两个 interface
  - `ClarifyPayload { message: string; dropped: string[] }` —— 对应
    `query_service._clarify_payload`（:112-116）的产出
  - `ScopeNoticePayload { trimmed: string[]; reason: string }` —— 对应
    `execute_sql.py:76-81` 的产出
  - ⚠️ **`scope_notice` 比 `sse-protocol/spec.md:61` 登记表多一个 `reason` 字段**。
    按实现写，不按登记表写——按登记表写会让 `reason` 变成类型外的字段，
    将来想显示「为什么被裁剪」时才发现拿不到

- [x] 3.2 `SSEChunk` 从 4 个成员扩到 6 个
  - 补 `| { clarify: ClarifyPayload }` 与 `| { scope_notice: ScopeNoticePayload }`
  - 注释从「SSE 四字段契约」改为「四个核心字段（L0，平级互斥）+ 两个已登记扩展字段（L1）」
  - **`result` 的类型不动**：后端 `dw_mysql_repository.execute_sql` 签名 `-> list[dict]`，
    实现 `return [dict(row) for row in result.mappings().fetchall()]`，
    `execute_sql.py:85` 直接 `writer({"result": result})`。前端 `Record<string, unknown>[]` **是对的**。
    （摸底阶段曾怀疑「后端推对象不是数组」，实测推翻，不改）

- [x] 3.3 `QueryState` 加 `clarify: ClarifyPayload | null`
  - 与 `error: string | null` 同为可空，`null` 表示本轮没有反问
  - 所有构造点补齐 `clarify: null`：`INITIAL_STATE`（`useSSE.ts:12`）与
    `turnToMessage`（`App.tsx:16`）。后者带注释说明「历史里取不到 clarify，
    因为 `chat_turn` 表没有存反问文案的字段」

## 4. 行为改动

- [x] 4.1 `applyChunk` 加 `clarify` 分支
  ```ts
  if ('clarify' in data) return { ...state, clarify: data.clarify, loading: false };
  ```
  - 位置：`error` 分支之后、`scope_notice` 之前
  - **不写 `state.error`**：`MessageList.tsx:50-54` 会把 error 渲染成红框 +「错误：」前缀，
    且 error 分支把 `steps` 全标成 `'error'`——把一个正常反问涂成「整条链路失败」
  - **停 `loading`**：`clarify` 是终止帧之一（`spec.md:117` 三选一：result / error / clarify）
  - 6 行注释写清「为什么不是 error」与「为什么必须停 loading」

- [x] 4.2 `applyChunk` 加 `scope_notice` 分支（显式忽略）
  ```ts
  if ('scope_notice' in data) return state;
  ```
  - **它与末尾的 `return state` 行为完全相同**，单独写出来是为了让
    「这两个扩展字段处置不同」在代码里可读——一个必须退化、一个允许忽略
  - 注释引 `spec.md:61` 原文与 `clarify` 形成对照

- [x] 4.3 `MessageList` 加 `ClarifyNotice` 组件（中性提示条）
  - +33 行 / -1 行，现 146 行
  - 颜色：`border-indigo-200 bg-indigo-50 text-indigo-900`（与用户气泡同色系）、
    **不是** red、**不带**「错误：」前缀、**不是** `bg-red-50`
  - 文案：`clarify.message` 原文直出（后端文案本身就是完整问句）
  - `dropped` 非空时渲染标签行：`已剔除的指标` + 每个指标一枚 indigo 小标签
  - 位置：`ProgressSteps` 之后、`SqlBlock` 之前（先看进度、再看反问、再看 SQL）
  - `AIReplay` 里加一行 `{state.clarify && <ClarifyNotice clarify={state.clarify} />}`

- [x] 4.4 `newThread` 开头先 abort
  ```ts
  abortControllerRef.current?.abort();
  ```
  - 9 行注释写清后果：「新增会话时在飞的 send 结束时 `setMessages(prev => [...])`，
    那次追加会落到**清空后的**列表上——新会话里凭空冒出一条属于旧会话的回答」
  - 并写明这**不需要改基线**：「基线的原话是「切换会话前先 abort」，没写「新建」；
    但两者是同一条不变式的两个入口，属实现加固，不涉及基线变更」
  - `handleSelect`（`App.tsx:54-61`）**未动**——摸底已确认它顺序正确（`abort()` 在 `selectThread` 之前）

## 5. 测试与反证

- [x] 5.1 `src/sse.test.ts` 4 条（87 行）
  | # | 用例 | 断言 |
  |---|---|---|
  | ① | clarify 不得丢失 | `clarify` 非 null、`message` 一致、`dropped` 一致、`error` 为 null、`steps` 无 error、`loading` 为 false |
  | ② | scope_notice 忽略但不中断 | 第一帧 `toBe(IDLE)`（同一对象），第二帧 `result` 仍到达 |
  | ③ | 心跳跳过 | `': ping'` / `': ping\n'` → null；混合块 `': ping\ndata: {...}'` → 取到真实帧 |
  | ④ | 未登记字段不抛错 | `consumeBlock` 返回 `{foo:1}`，`applyChunk` 后 `toBe(state)`、`error` 仍 null |

  - ① 是**违约项**，② 是**对照组**（证明「忽略」在 `scope_notice` 上是合法的）
  - ③④ 各多断言一层：③ 加了混合块（心跳与真实帧同块），④ 分两层断言
    （解析层原样交出 + 分派层兜底忽略）

- [x] 5.2 **反证①：修复前先跑红**
  ```
  ❯ src/sse.test.ts (4 tests | 1 failed) 8ms
    × ① clarify 帧不得丢失（spec.md:62 要求退化为提示，不是静默丢弃） 5ms
    ✓ ② scope_notice 被忽略但不中断渲染（后续 result 仍到达） 1ms
    ✓ ③ 心跳行被跳过（: ping 不产生帧） 0ms
    ✓ ④ 未登记字段被忽略、不抛错、state 不变 0ms

  FAIL  src/sse.test.ts > ... > ① clarify 帧不得丢失
  AssertionError: expected null not to be null
   ❯ src/sse.test.ts:38:30
      38|     expect(next.clarify).not.toBeNull();
  ```
  - 这一步是**本次唯一能证明「违约真实存在」的证据**：先写测试、先跑红、再改代码。
    如果测试是改完代码才补的，它只能证明「现在是对的」，证明不了「之前是错的」
  - 红的位置在 `expect(next.clarify).not.toBeNull()`，正是缺失的那个字段
  - 此时 D 尚未做，`applyChunk` 仍只有 4 个分支 → `clarify` 落到 `return state`

- [x] 5.3 做完 4.1 后复跑 → 4 条全绿
  ```
  ✓ src/sse.test.ts (4 tests) 5ms
  Test Files  1 passed (1)
        Tests  4 passed (4)
  ```

- [x] 5.4 **反证②：去掉 newThread 的 abort → 串会话**
  - 把 `abortControllerRef.current?.abort();` 临时注释掉，用无头 Chrome 复跑同一脚本：
    ```
    sent, waiting 6s then clicking 新建会话...
    in-flight (执行进度 visible): true
    --- 点新建后立刻 ---
    cleared
    执行进度            ← ← ← 新会话里冒出来的
    leaked 执行进度: true
    ```
  - 恢复后再跑同一脚本：
    ```
    in-flight (执行进度 visible): true
    --- 点新建后立刻 ---
    cleared
    leaked 执行进度: false
    ```
  - 这条反证把 4.4 从「听起来有道理」变成「实测确实会串」。已恢复

## 6. 手工验证（前端无渲染测试，只能人眼）

- [x] 6.1 场景 1：指标全不可见（C17 那句）→ 中性提示条
  - 身份 `franchisee`，问「深圳各门店 2026 年 11 月的自有品牌占比是多少」
  - 后端实推（`curl` 直连确认）：
    ```
    data: {"clarify": {"message": "你的权限看不到「private_label_share」，要看销售额吗？",
                       "dropped": ["private_label_share"]}}
    ```
  - 前端渲染（浏览器 DOM 文本）：
    ```
    执行进度
    解析数据辖域 / 辖域解析完成（7 家门店）/ ... / 附加辅助上下文
    你的权限看不到「private_label_share」，要看销售额吗？
    已剔除的指标
    private_label_share
    ```
  - 样式实测（`getComputedStyle`）：容器 `bg = oklch(0.962 0.018 272.314)`（indigo-50 系）、
    `border = oklch(0.87 0.065 274.039)`（indigo-200 系）；**全页 `rgb(254,242,242)`
    （red-50）元素数 = 0** → 不是红框，也没有「错误：」前缀
  - 截图：`/tmp/scene1.png`（临时文件，不入库）

- [x] 6.2 场景 2：对比窗口越界 → 同一提示条，无 dropped 标签
  - 身份 `hq_admin`，问「2026 年 11 月的销售额比 10 月涨了多少百分比」
  - 后端实推：
    ```
    data: {"clarify": {"message": "数据库里 2026 年 10 月 没有数据，当前有数据的时间范围是
                       20261109 ~ 20261208，无法计算与它的对比。请换一个范围内的对比时间，
                       或改为只查询有数据的那个时段。", "dropped": []}}
    ```
  - 前端渲染：进度到「对比窗口无数据，需反问」后出现提示条，**无「已剔除的指标」标签行**
    （`dropped` 为空 → 标签行不渲染，符合设计）
  - 这条同时证明了「两种 clarify 来源（指标级 / 时间窗口级）共用同一条渲染路径」

- [x] 6.3 验证手段本身的两个坑（记下来，别再踩）
  1. **不能用 localStorage 换身份**：`apiFetch` 里
     `import.meta.env.VITE_DEV_TOKEN || localStorage.getItem('token') || null`，
     构建期注入的值永远赢。写 localStorage 无效
  2. **不能在页面内改 `window.fetch`**：探针脚本原先放在 `frontend/` 下，
     Vite 监听到新文件就触发全量重载，钩子随旧 document 一起消失
     （表现为「明明返回 hooked，请求仍是 401、`__reqs` 为空」）。
     `addScriptToEvaluateOnNewDocument` 也试过，未 `Page.enable` 时不生效
  3. **最终可行的做法**：CDP 的 `Network.setExtraHTTPHeaders` 在网络层加 Authorization
     —— 不依赖页面上下文，重载也不丢

## 7. 验收

- [x] 7.1 `npm run test` → **4 passed**
  ```
  ✓ src/sse.test.ts (4 tests) 5ms
  Test Files  1 passed (1)
        Tests  4 passed (4)
     Duration  226ms
  ```

- [x] 7.2 `npm run build` 通过（`tsc -b` 会检查 test 文件的类型）
  ```
  > tsc -b && vite build
  ✓ 620 modules transformed.
  dist/index.html                     0.46 kB
  dist/assets/index-B94ETxvy.css     23.68 kB
  dist/assets/index-3Ws-BeCR.js   1,351.39 kB
  ✓ built in 3.10s
  ```
  - 唯一的提示是既有的 chunk >500kB 警告（echarts 体积），**与本项无关**
  - 恢复 abort 后复跑：`✓ built in 745ms`

- [x] 7.3 `npm run lint` → 0 errors，1 warning（**既有**）
  ```
  ! react(refs): Cannot access refs during render
    ,-[src/hooks/useSSE.ts:89:52]
  88 |   const threadIdRef = useRef<string>(getThreadId());
  89 |   const [threadId, setThreadId] = useState<string>(threadIdRef.current);

  Found 1 warning and 0 errors.
  ```
  - **这条 warning 不是本次引入的**：`git show HEAD:...useSSE.ts | grep -n "useState<string>(threadIdRef.current)"`
    → `42:`（HEAD 版本第 42 行就有），本次只是行号从 42 变成 89
  - 不修的理由：改它要重排 `threadId` 的初始化（`useState(() => getThreadId())`），
    属另一个变更；且它是 warning 不是 error，`npm run lint` 退出码 0

- [x] 7.4 后端 `pytest` → **248 passed**（未动后端，回归确认）
  ```
  ........  [100%]
  248 passed, 1 warning in 15.21s
  ```

- [x] 7.5 `check_contracts` 七条全 PASS
  ```
  [1/7] gitignore 误伤      ... OK
  [2/7] 向量点数一致        ... OK（column 72/72, metric 17/17）
  [3/7] L0 条款映射         ... OK（11 条已登记）
  [4/7] tasks 完成度        ... OK（0 个在途变更，均已完成）
  [5/7] proposal 格式       ... OK（0 个在途变更均合规）
  [6/7] 文档数字一致        ... OK（12 组数字与真值一致）
  [7/7] 证据校验            ... OK（1 个作用域通过）
  [check_contracts] PASS
  ```
  - 注意 ④⑤ 显示的是「0 个在途变更」——这是**跑在变更目录建成之前**的输出。
    建成后再跑应显示 1 个。见 7.6

- [x] 7.6 变更目录建成后复跑七条（在途变更 = 1）
  - 见 `verification.md` 的最终输出

## 8. 文档

- [x] 8.1 `roadmap/11` J1：剩余工作总览第 8 项工期「半天」→「1 天（含 clarify 修复 + 3 个 abort 入口）」
  - ⚠️ 写「3 个 abort 入口」是**摸底时的说法，本次只修了 1 个**（`newThread`）。
    另外两个入口是「删当前会话」与「点 + 新建会话」，**两者最终都走 `newThread`**，
    所以修 `newThread` 一处就覆盖了三个入口。工期按实际记 **1 天**

- [x] 8.2 `roadmap/11` J2：待升级项「前端丢弃 clarify 帧」标为已修复
  - 三列都改：项名加删除线、现状列加删除线、处置列改为 `✅ 已修复（frontend-sse-test，2026-12-24）`
    + 修复内容 + 4 条测试 + 两个场景 + **遗留（不落库）**

- [x] 8.3 `roadmap/11` J3：新增待升级项「`scope_notice` 前端不显示」
  - 明确写「基线 `spec.md:61` 明确允许忽略（前端现行为**不算违约**）」，
    「产品上希望显示提示条属**需求变更**，需改基线降级列」
  - 处置列写清四步：改基线降级列 + `applyChunk` 存 `QueryState` + `MessageList` 渲染 +
    把测试②改成断言提示条出现，并标注「两侧都是基线改动，要走 delta」

- [x] 8.4 `roadmap/11` **额外**新增待升级项「`clarify` 帧不落库（刷新即丢）」
  - 这条是 H 手工验证时**新发现**的，不在任务书 J3 范围内，但必须记：
    即时体验修好了，刷新后那一轮仍是空白
  - 根因：`chat_turn` 只有 4 列，没有存反问文案的字段
  - 修法写清「加列要走迁移脚本（参考 `scripts/migrate_add_owner.py`）」+
    「触发条件：出现「刚才它明明提示我了，刷新就没了」的反馈」

- [x] 8.5 `roadmap/11` 顺带修正两处**已过期**的表述
  - 「契约违约」表 #5 的处置列：`sse-protocol 6 条里 3 条只能靠 file_contains`
    → `✅ 已修（frontend-sse-test...）`+ 4 条测试覆盖哪四件事
  - 「列被剔除有三种反馈强度」那行：原文写「`clarify` 才是真违约……修法：……」
    已改为「`clarify` 已于 2026-12-24 修掉」，并把 `scope_notice` 的结论接到新增待升级项
  - 「而探针七条与 164 单测都发现不了」→ 164 是 12-17 的数，现为 **248**；
    改为「当时 248 条后端单测」并补一句「前端那 0 条更是连『已实现的东西』都没测」
  - 「处置顺序建议」里的 `#5（前端测试，成本最高）` 补 `✅ 已于 2026-12-24 完成`

## 明确不做

- 未改基线 `sse-protocol/spec.md`（`clarify` 的降级要求本来就写对了，是实现没跟上）
- 未改后端一行（248 passed 未变）
- 未给 `clarify` 加落库字段（要加列 + 迁移，另记待升级项）
- 未修 `test_agent_mock.py`（既有缺陷，缺 `identity`，与本项无关）
- 未测 hook 层（`send` 的读流循环 / `AbortError` 分支 / `loadingRef` 防重复）——
  那要 mock `ReadableStream` + 挂载组件，是另一个量级
- 未改 `dist/`（`npm run build` 会重写它，已在 `.gitignore`）
