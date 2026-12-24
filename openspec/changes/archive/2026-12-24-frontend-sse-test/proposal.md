# Proposal

## 说明

本变更是 **M4 之后的第 6 项**（前端测试 · 含 SSE 契约），对应 `roadmap/11` 剩余工作总览第 8 项
与「契约违约 #5：前端解析 SSE 契约 —— 前端零测试」。

它不改任何后端行为、不改任何基线契约文本、不引入新依赖到运行时
（vitest 只进 `devDependencies`）。改的全部是前端：一件是**真违约的修复**
（`clarify` 帧被静默丢弃），三件是**测试基建**（vitest + 4 条纯函数测试 + 导出两个函数）。

## Why

### 1. `clarify` 是唯一有明确基线要求却没实现的一条

`sse-protocol/spec.md:62` 对 `clarify` 的降级要求逐字是：

> 忽略该帧，**退化为纯文本展示 error 或提示**

对照同一张表上一行 `scope_notice`（`spec.md:61`）：

> 忽略该帧，**不显示提示**，不中断渲染

两条要求**处置不同**：`scope_notice` 允许彻底忽略，`clarify` 要求必须退化。
而前端 `applyChunk`（`useSSE.ts:21`）只有四个分支，两个扩展字段都落到末尾的
`return state`——前者合规、后者违约，代码里却看不出区别。

**真实后果比"渲染成错误"更糟：是完全没有输出。** 2026-12-24 实测：

```
POST /api/query  (franchisee 问「深圳各门店 2026 年 11 月的自有品牌占比」)
data: {"stage": "解析数据辖域"}
... 11 条 stage ...
data: {"clarify": {"message": "你的权限看不到「private_label_share」，要看销售额吗？",
                   "dropped": ["private_label_share"]}}
```

流正常结束，`error` / `result` / `sql` 全为 `null`，`steps` 停在最后一条 `running`。
用户看到的是：进度条走完、**一句话都没有**。而且 `outcome=clarify` 会正常落库
（`result_json` / `error_text` 均为 NULL），刷新后那一轮依然是空白。

### 2. 前端 0 条测试，导致契约只能靠 `file_contains` 证明

`sse-protocol` 6 条需求里 3 条此前只能靠「文件里有这段字面」登记为 MAPPED。
这是 `needs-mapping-tristate` 刚立下的三态里**最弱的一档**：`file_contains` 只证字面存在，
不证行为。而「心跳被跳过」「未知字段不报错」这类契约，本质上**是纯函数行为**，
一条断言就能钉死，此前却一条都没有。

### 3. `newThread` 不 abort，会串一条旧会话的回答到新会话

基线的原话是「切换会话前先 abort」（`conversation-storage/spec.md:100`），
`handleSelect`（`App.tsx:57-58`）顺序是对的。但 `newThread`（侧边栏「+ 新建会话」直传它）
只重置 state、不 abort。后果：在飞的 `send` 结束时执行
`setMessages(prev => [...prev, 本轮])`，这次追加落到**已清空**的列表上——
新会话里凭空冒出一条属于旧会话的回答。

这条**不需要改基线**：它是同一条不变式（换会话 = 不能有旧请求在跑）的第三个入口，
属实现加固，不是契约变更。

## What Changes

### A. 装 vitest，只进 devDependencies

```
npm install -D vitest        # 5.1.2
```

- **不装 jsdom / happy-dom / @testing-library**：4 条测试全是纯函数测试，不渲染组件。
- `vite.config.ts` 的 `defineConfig` 来源从 `vite` 换成 `vitest/config`
  —— 二者返回值相同，但只有后者类型里带 `test` 段；用 `vite` 的加 `test` 会类型报错，
  而 `tsc -b` 会检查本文件。
- `test: { environment: 'node', include: ['src/**/*.test.ts'] }`
- `package.json` 加 `"test": "vitest run"`
- 测试文件放 `src/` 下（与源码同受 `tsc -b` 检查）。代价：`verbatimModuleSyntax` 要求
  type-only import 写 `import type`；`noUnusedLocals` 要求不留未用变量。
  **不开 `globals`**，显式 `import { describe, it, expect } from 'vitest'`
  —— 开 globals 要改 `tsconfig.app.json` 的 `types`，那会波及生产代码的类型环境。

### B. 导出两个纯函数（本项唯一的结构改动）

- `applyChunk` 加 `export`
- `consumeBlock` 从 `send` 的内部闭包提为模块级函数并导出，
  签名改成 `(block: string) => SSEChunk | null`（跳过非 `data:` 行 / JSON 解析失败 → `null`）

理由：不导出就只能 mock `ReadableStream` + `renderHook` 造流，
成本从「4 行断言」变成「造流 + 等异步 + 断言 setState」，且失败更难定位。
`send` 内部改用一个 6 行的 `consume` 闭包调它，读流与切块逻辑一行未动。

### C. `types.ts` 补两个帧类型 + `QueryState.clarify`

```ts
| { clarify: ClarifyPayload }          // { message: string; dropped: string[] }
| { scope_notice: ScopeNoticePayload } // { trimmed: string[]; reason: string }
```

**按实现写，不按 spec 登记表写**：实测 `scope_notice` 比登记表多一个 `reason` 字段
（`execute_sql.py:76-81` 推的是 `{trimmed, reason}`）。
**`result` 的类型不动**——后端 `dw_mysql_repository.execute_sql` 返回 `list[dict]`，
前端 `Record<string, unknown>[]` 是对的（摸底时「后端推对象不是数组」的说法不成立）。

### D. `applyChunk` 补两个分支

```ts
if ('clarify' in data) return { ...state, clarify: data.clarify, loading: false };
if ('scope_notice' in data) return state;   // 显式写出，与上面的「必须退化」形成对照
```

**刻意不写 `state.error`**：`MessageList.tsx:50-54` 会把 error 渲染成红框 +「错误：」前缀，
且 error 分支会把所有 steps 涂成 `'error'`——等于把一个正常的反问说成「整条链路失败」。
`clarify` 是终止帧之一（`spec.md:117` 三选一），所以停 `loading`。

### E. `MessageList` 加中性提示条

`ClarifyNotice`：indigo 系（与用户气泡同色系）、无「错误：」前缀、
`message` 原文直出（后端文案本身就是完整问句）、`dropped` 非空时渲染小标签。
位置在进度条之后、SQL 块之前。

### F. `newThread` 开头先 abort

```ts
abortControllerRef.current?.abort();
```

`handleSelect` **不动**（它本来就对）。

### G. `src/sse.test.ts` 4 条

① clarify 不丢失 / ② scope_notice 忽略但不中断（对照组）/ ③ 心跳跳过 / ④ 未登记字段不抛错。

## 明确不做

- **不改基线 `sse-protocol/spec.md`**：`clarify` 的降级要求本来就写着「退化为提示」，
  是实现没跟上，不是契约要改。`scope_notice` 的「不显示提示」属合法忽略，
  产品上想显示是**需求变更**，另记待升级项。
- **不改后端**：`chat_turn` 表没有存 clarify 文案的字段，所以刷新后提示条会消失。
  这是数据模型缺口，加列要走迁移，本次不夹带（已记 roadmap/11）。
- **不测渲染**：没有 jsdom，`ClarifyNotice` 的视觉只能人眼验证（H 两个场景）。
- **不修 `test_agent_mock.py`**：既有缺陷（缺 `identity`），与本项无关。
- **不动 `dist/`**：`npm run build` 会重写它，`dist` 已在 `.gitignore`。

## 结果

| 项 | 改前 | 改后 |
|---|---|---|
| 前端测试文件 | 0 | 1（4 条） |
| 前端测试依赖 | 0 | 1（vitest，仅 dev） |
| `SSEChunk` 成员 | 4 | 6 |
| clarify 帧 | 静默丢弃 | 中性提示条 + dropped 标签 |
| 新建会话时在飞请求 | 不 abort（串消息） | 先 abort |
| 契约违约 #5 | 未修 | ✅ 已修 |

后端 pytest **248 passed 未变**（本次零后端改动）。

## 风险评估

1. **`clarify` 的显示形态是产品决策，本次按「中性提示条」定**（中）
   —— 选了 indigo 不是 red、不加「错误：」前缀，理由是这个帧的语义是「需要你再说明一下」。
   如果产品后来希望它更像对话（可点击的「是/否」按钮），那是另一个变更：
   `clarify` 帧里目前没有机器可读的选项，只有一句人话文案。
2. **导出 `applyChunk` 扩大了模块 API 面**（低）—— 但它本来就是纯函数，
   导出只是让测试能碰它；没有人会从组件里 import 它（不是 hook 的一部分）。
3. **测试放 `src/` 会让 `tsc -b` 也检查测试文件**（低）—— 这是刻意的：
   测试文件的类型错误同样是错误。代价是 `verbatimModuleSyntax` 与 `noUnusedLocals`
   对测试文件同样生效，写的时候要注意。
4. **`vitest` 的 peer 依赖 vite 版本**（低）—— 实测 `vitest@5.1.2` 接受
   `vite ^6.4 || ^7 || ^8`，本项目 8.4.1 在范围内；`@types/node ^26.6.6` 也满足 `^22 || >=24`。

## 已知局限

### 1. 4 条测试只覆盖两个纯函数，不覆盖 hook 本身

`send` 的读流循环、`AbortError` 分支、`loadingRef` 防重复、`setMessages` 的累积时机
——这些全在 hook 里，没有测试。要测它们必须 mock `ReadableStream` + 挂载组件，
那是另一个量级的工作。**本项只把「纯函数层的契约」钉住**，hook 层仍靠人眼与评测。

### 2. 提示条刷新即消失（数据模型缺口）

`chat_turn` 只有 `query / sql_text / result_json / error_text` 四列。
反问那一轮落库后其余全 NULL，`turnToMessage` 只能填 `clarify: null`。
即时体验已修，**刷新后那一轮只剩进度条**。已记 roadmap/11，需加列 + 迁移脚本。

### 3. `dropped` 里的指标名是机器名不是业务名

实测推的是 `["private_label_share"]`（英文列名），不是「自有品牌占比」。
提示条如实显示机器名——这比不显示好，但对业务用户仍不友好。
根因在 `filter_metric._clarify_message(dropped)` 用的是召回后的指标键名。
改它要让 `metric_info` 提供中文名，属后端改动，本次不夹带。

### 4. 手工验证用的是无头 Chrome + CDP 注入身份，不是真人点击

两个场景的截图与 DOM 结构都验过（确认提示条是 indigo、页面内红色背景元素数为 0），
但「好不好看 / 会不会误认为是错误」这类判断，仍需要真人看一次。
