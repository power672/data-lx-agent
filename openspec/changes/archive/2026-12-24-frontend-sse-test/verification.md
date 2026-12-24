# 验收结论：frontend-sse-test

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-24 |
| 范围 | 前端 vitest 基建 + 4 条 SSE 解析契约测试 + `clarify` 帧修复 + `newThread` abort |
| 输入 | `sse-protocol/spec.md:61-62`（两个扩展字段的降级要求）、`conversation-storage/spec.md:96-104`（前端契约） |
| 后端影响 | **零**（248 passed 未变） |

## 一、本项的核心是「先红后绿」

违约的证明不在最终那 4 条绿测试里，而在**改代码之前先跑出的那条红**：

```
❯ src/sse.test.ts (4 tests | 1 failed) 8ms
  × ① clarify 帧不得丢失（spec.md:62 要求退化为提示，不是静默丢弃） 5ms
  ✓ ② scope_notice 被忽略但不中断渲染（后续 result 仍到达） 1ms
  ✓ ③ 心跳行被跳过（: ping 不产生帧） 0ms
  ✓ ④ 未登记字段被忽略、不抛错、state 不变 0ms

FAIL  src/sse.test.ts > SSE 前端解析契约 > ① clarify 帧不得丢失
AssertionError: expected null not to be null
 ❯ src/sse.test.ts:38:30
    38|     expect(next.clarify).not.toBeNull();
```

如果测试是改完代码才补的，它只能证明「现在是对的」，**证明不了「之前是错的」**。
本次刻意把顺序做成 先写测试 → 跑红 → 改代码 → 转绿，红的位置正好落在缺失的那个字段上。

## 二、`clarify` 与 `scope_notice` 的处置必须分开

这是本项最容易做错的一处。两条要求来自同一张表的相邻两行，但方向相反：

| 字段 | spec 逐字 | 含义 | 本次实现 |
|---|---|---|---|
| `scope_notice` | `spec.md:61`「忽略该帧，**不显示提示**，不中断渲染」 | 允许彻底忽略 | `if ('scope_notice' in data) return state;` |
| `clarify` | `spec.md:62`「忽略该帧，**退化为纯文本展示 error 或提示**」 | 必须让用户看见 | `return { ...state, clarify: data.clarify, loading: false };` |

修复前两者走同一个 `return state`：前者合规、后者违约，**代码里看不出区别**。
所以 `scope_notice` 那一支被显式写了出来（尽管与末尾兜底等价）——
让「一个允许忽略、一个必须退化」在源码里可读，而不是靠读者去查两条 spec。

测试②就是这条的对照组：它断言的不是「`scope_notice` 被处理」，
而是「被忽略、且**不中断**」（第二帧 `result` 仍到达）。
没有这条对照，将来有人把 `scope_notice` 也改成「必须显示」，测试不会红。

## 三、为什么不塞 `state.error`

三条理由，任一条都足够：

1. `MessageList.tsx:50-54` 会把 `error` 渲染成 `border-red-200 bg-red-50` +「错误：」前缀
2. `applyChunk` 的 error 分支会把**所有 steps** 标成 `status: 'error'`
3. `spec.md:74` 明确「WHEN 后端需要反问而非报错 → 推 `clarify` 帧而非 `error` 帧」

塞进 `error` 等于把后端刻意做的区分又抹掉，且把一个正常反问说成「整条链路失败」。
提示条用 indigo（与用户气泡同色系）、文案原文直出、无前缀——语义上归到「助手在说话」一侧。

## 四、两个真实场景的实测记录

### 场景 1：指标全不可见

身份 `franchisee`，问「深圳各门店 2026 年 11 月的自有品牌占比是多少」。

后端实推（`curl` 直连，剥掉 stage 帧）：

```
data: {"clarify": {"message": "你的权限看不到「private_label_share」，要看销售额吗？",
                   "dropped": ["private_label_share"]}}
```

前端渲染（无头 Chrome 抓 `document.body.innerText`）：

```
执行进度
解析数据辖域
辖域解析完成（7 家门店）
识别组织范围
...
附加辅助上下文

你的权限看不到「private_label_share」，要看销售额吗？

已剔除的指标
private_label_share
```

样式实测（`getComputedStyle`）：

| 检查 | 实测值 |
|---|---|
| 容器背景 | `oklch(0.962 0.018 272.314)`（indigo-50 系） |
| 容器边框 | `oklch(0.87 0.065 274.039)`（indigo-200 系） |
| 容器文字 | `oklch(0.359 0.144 278.697)`（indigo-900 系） |
| 标签背景 | `oklch(0.93 0.034 272.788)`（indigo-100 系） |
| **全页 `rgb(254,242,242)`（red-50）元素数** | **0** |

最后一行是关键：**它证明提示条不是红框**，不是靠肉眼判断，是靠数页面里有没有红色容器。

### 场景 2：对比窗口越界

身份 `hq_admin`，问「2026 年 11 月的销售额比 10 月涨了多少百分比」。

```
data: {"clarify": {"message": "数据库里 2026 年 10 月 没有数据，当前有数据的时间范围是
                   20261109 ~ 20261208，无法计算与它的对比。请换一个范围内的对比时间，
                   或改为只查询有数据的那个时段。", "dropped": []}}
```

渲染结果：进度走到「对比窗口无数据，需反问」后出现提示条，
**没有「已剔除的指标」标签行**（`dropped` 为空 → 标签行不渲染）。

这条同时证明了**两种 clarify 来源（指标级 / 时间窗口级）共用同一条渲染路径**——
它们分别由 `filter_metric._clarify_message` 与 `add_extra_context._unmeasurable_clarify` 产出，
文案风格差很远，但帧结构一致，前端不需要分支。

## 五、`newThread` 的 abort：反证过的，不是想当然

基线的原话是「切换会话前先 abort」（`conversation-storage/spec.md:100`）。
摸底时确认 `handleSelect`（`App.tsx:57-58`）顺序是对的，**但 `newThread` 不是**。

**反证：注释掉 `abort()` 后复跑同一脚本**

```
sent, waiting 6s then clicking 新建会话...
in-flight (执行进度 visible): true
--- 点新建后立刻 ---
cleared
执行进度                     ← 新会话里冒出来的旧回答
leaked 执行进度: true
```

**恢复后再跑**

```
in-flight (执行进度 visible): true
--- 点新建后立刻 ---
cleared
leaked 执行进度: false
```

机理：`newThread` 调 `setMessages([])`，而在飞的 `send` 在流结束后执行
`setMessages(prev => [...prev, 本轮])`。那次追加落到**已清空**的列表上。
刷新即消失（库里写的仍是旧 thread_id），但用户当时看到的确实是错的。

「3 个 abort 入口」的实际含义：删当前会话（`handleDelete` → `newThread`）、
点「+ 新建会话」（`Sidebar` 直传 `newThread`）、以及将来的其它 `newThread` 调用方——
**三者最终都走 `newThread`，所以修一处覆盖三个**。这是它比「逐个入口加 abort」更值得做的原因。

## 六、验证手段本身踩过的坑（写进档案，避免重犯）

摸底阶段没有这些结论，是实测撞出来的：

| 尝试 | 结果 | 原因 |
|---|---|---|
| 写 `localStorage.setItem('token', ...)` 换身份 | 无效，仍 401 | `apiFetch` 里 `import.meta.env.VITE_DEV_TOKEN \|\| localStorage...`，**构建期注入的值永远赢** |
| 页面内改 `window.fetch` | 钩子明明返回 `hooked`，请求不带、`__reqs` 为空 | 探针脚本放在 `frontend/` 下，**Vite 监听到新文件就全量重载**，钩子随旧 document 消失 |
| `Page.addScriptToEvaluateOnNewDocument` | `hook installed: false` | 未先 `Page.enable` 时不生效 |
| **`Network.setExtraHTTPHeaders`** | ✅ 可用 | 在网络层加头，不依赖页面上下文，重载也不丢 |

另有一条与本项无关但顺手确认的：`frontend/.env.local` 里
`VITE_DEV_TOKEN=` 是**赋值了但为空**的情形，
`apiFetch` 用 `\|\|` 而非 `??` 正是为此（空字符串要视为「没有」）——
那处注释写对了，本次没有改动它。

## 七、验收数字

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | `npm run test` | 4 passed | ✅ `4 passed (4)`，`Duration 226ms` |
| 2 | `npm run test`（D 之前） | ① 红 | ✅ `1 failed \| 3 passed`，`expected null not to be null` |
| 3 | `npm run build` | 通过 | ✅ `✓ built in 3.10s`，`620 modules transformed` |
| 4 | `npm run lint` | 0 error | ✅ `0 errors`，1 warning（**HEAD 版本第 42 行就有**，非本次引入） |
| 5 | 后端 `pytest` | 248 passed | ✅ `248 passed, 1 warning in 15.21s` |
| 6 | `check_contracts` 七条 | 全 PASS | ✅ 见下 |
| 7 | 手工场景 1 | 中性提示条 | ✅ DOM 文本 + `getComputedStyle` + 红色元素数 0 |
| 8 | 手工场景 2 | 同上，无 dropped 标签 | ✅ `dropped: []` → 标签行不渲染 |
| 9 | 反证：去掉 abort | 串会话 | ✅ `leaked 执行进度: true` |
| 10 | 恢复 abort | 不串 | ✅ `leaked 执行进度: false` |

## 八、`check_contracts` 七条（变更目录建成后）

```
[1/7] gitignore 误伤      ... OK
[2/7] 向量点数一致        ... OK（column 72/72, metric 17/17）
[3/7] L0 条款映射         ... OK（11 条已登记）
[4/7] tasks 完成度        ... OK（1 个在途变更，均已完成）
[5/7] proposal 格式       ... OK（1 个在途变更均合规）
[6/7] 文档数字一致        ... OK（12 组数字与真值一致）
       （仅校验上述 12 组数字；文档的文字描述不在校验范围，仍靠人工）
[7/7] 证据校验            ... OK（1 个作用域通过）
       （LIE/STALE/BROKEN → FAIL；UNMAPPED 不致命，是真欠账，见 roadmap/11）
[check_contracts] PASS
```

## 九、遗留（已记 roadmap/11）

### 1. `clarify` 帧不落库 → 刷新即丢

`chat_turn` 只有 `query / sql_text / result_json / error_text` 四列。
反问那一轮落库后其余全 NULL，`turnToMessage` 只能填 `clarify: null`。
**即时体验已修，刷新后那一轮仍只剩进度条。**

修法：加一列 `clarify_text` + `_persist_turn` 传参 + `TurnDTO` / `turnToMessage` 补字段。
加列要走迁移脚本（参考 `scripts/migrate_add_owner.py`），历史 NULL 行保持 `clarify: null`。
**不建议复用 `error_text`**——语义混淆（一个是「失败」，一个是「需要你补充」），
且会让「有多少轮是反问」这个统计变得不可查。

### 2. `dropped` 里是机器名

实测推 `["private_label_share"]`，不是「自有品牌占比」。提示条如实显示机器名——
比不显示好，但对业务用户不友好。根因在 `filter_metric._clarify_message(dropped)`
用的是召回后的指标键名，改它要让 `metric_info` 提供中文名。

### 3. `scope_notice` 仍不显示（合法，但产品上可能要）

`spec.md:61` 允许忽略，**前端现行为不算违约**。产品上想显示「已隐藏 N 列」
属需求变更，两侧都要动（基线降级列 + 前端渲染），要走 `sse-protocol` 的 delta。

### 4. hook 层零测试

4 条测试只覆盖两个纯函数。`send` 的读流循环、`AbortError` 分支、
`loadingRef` 防重复、`setMessages` 的累积时机——全在 hook 里，没有测试。
要测它们必须 mock `ReadableStream` + 挂载组件，是另一个量级。
**本项的边界就到这里**：把「纯函数层的契约」钉住，hook 层仍靠人眼与评测。

## 十、一个必须承认的偏差

任务书写的是「3 个 abort 入口」，本次**只改了一处代码**（`newThread` 开头）。

这不是偷工：三个入口（删当前会话 / 点 + 新建会话 / 其它 `newThread` 调用方）
最终都汇聚到 `newThread`，改一处即覆盖三处，且有反证证明「不改会串」。
但**如果将来有人新增一个不经过 `newThread` 的换会话路径**（比如 URL 路由直接改 thread_id），
这个覆盖就会漏。真正的防线是把 abort 收进一个「换会话」的唯一入口，
而不是依赖每个调用方记得调——那是重构，不在本项范围。
