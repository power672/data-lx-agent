## 说明

本变更的代码与文档改动先于档案落地（2026-12-24），因此本文档是**补记体**——
不是「打算做什么」，而是「已经做了什么、为什么这么做、哪些地方判断错了」。
所有数字都是实测值，不是估计。

补记的直接原因：动手时先做了一个摸底（只读，Q1–Q6），摸底推翻了原先的
「把 25/68 补到 68/68」这个目标。所以本变更的名义是「补映射」，
实际做的是**把指标本身修好，再谈补**。

## Why

### 1. 分母是错的，所以任何覆盖率都不可信

摸底实测：

```
$ uv run python scripts/check_evidence.py --specs
基线 Requirement 共 69 条；已登记映射 25 条
  MAPPED 25 / BROKEN 0 / UNMAPPED 44
```

**69**，不是 68。差的那一条是 `sse-protocol#终止帧不变式 [L0]`——
它只在探针③ 的 `L0_MAP`（`check_contracts.py:41-54`）里登记，
没进 `spec_verifiers.yaml`。`roadmap/11:117` 与 `AGENTS.md:98` 都写「25/68」，
`UNMAPPED 43` 也少数 1（实为 44）。

一个分母都错的覆盖率指标，补到 100% 也没有意义——它连「100% 是什么」都说不清。

### 2. 「68/68」这个目标本身不成立

三条理由，任何一条都足以否掉它：

- **分母错**：实为 69，见上。
- **C 档 15 条永远无法诚实映射**。它们分三类：纯结构条目（已知边界 / 验收标准 /
  关系说明，不产生可观测行为）、流程约束（口径变更流程 / 参数变更规则，
  靠人遵守、无代码路径可触发）、需真实外部条件（重建幂等要连跑两次完整重建、
  组织解析审计要造数据）。给它们造判据只能造出假判据。
- **原有 25 条里已有 6 条是假映射**（详见 What Changes 的 E 节）。
  也就是说「25」这个分子本身也虚高。

### 3. 真正的问题不是「映射少」，是「映射在撒谎」

原文件只有两态：**有映射 / 没映射**。这逼出了三种病：

| 病 | 表现 |
|---|---|
| 无法验证的条目被迫写成 `manual` | `eval_check` 里 `if kind == "manual": return True` —— 「有归属、无判据」，但它算 **MAPPED** |
| 或者干脆不登记 | 混进 UNMAPPED 里，和「没人认领的欠账」长得一模一样，看不出区别 |
| 假映射发现不了 | `pytest_collects` 只 `--collect-only` 数条数、**不执行**，测试里断言什么它完全不看；`file_contains` 只查字面（甚至查到过注释） |

于是「25/69」这个数字是**自己夸自己**：4 条 `manual` 在里面充数，
2 条查注释的 `file_contains` 也在里面充数。

### 4. 为什么现在做

第 7 项排期是「补 43 条需求映射（25/68 → 68/68）」。摸底结论是这个目标要改。
**先修指标，再补数**——否则补完仍然是假的。

## What Changes

### A. 先修分母（三处）

| 位置 | 原 | 改 |
|---|---|---|
| `roadmap/11:117` 待升级项「需求验证器映射」 | `25 / 68`，`UNMAPPED 43` | `25 / 69`，`UNMAPPED 44` |
| `roadmap/11:129-131` 的分档说明 | 「内部机制的 43 条仍延后（68 - 25 = 43）」 | `44 条（69 - 25 = 44）` + 一段修正说明 |
| `roadmap/11:276` 剩余工作总览第 7 项 | 「补 43 条需求映射（25/68 → 68/68）」 | 「需求映射三态化（25/69 → 40 有验证 + 21 显式无验证 + 8 待补）」 |
| `AGENTS.md:98` 下一步指针 | 同上 | 同上 |

修正说明里写清了差的那一条是哪条、为什么漏
（`终止帧不变式` 只在 `L0_MAP`、不在 yaml），避免下次又数错。

### B. `check_evidence.py` 加 `no_machine_check`（本变更的核心）

新增 check 类型，**必须带两个字段**：

- `reason`：为什么不能机械验证，**≥20 字**，须说清属于三类里的哪一类；
- `owner`：谁认领这条。

缺任一字段、或 `reason` 不足 20 字 → **BROKEN**（不是「通过」，也不是「跳过」）。

为什么是 BROKEN 而不是警告：这条的目的是**让「无法验证」变贵**。
如果删掉 `reason` 只是掉一行警告，那下次有人嫌长就会删掉，指标随即变好看。

`manual` 保留兼容（历史变更的 `tasks.evidence.yaml` 里在用），
但在 `--specs` 视图里与 `no_machine_check` **归入同一列**、都不计入 MAPPED。
⚠️ 特意**没有**把 `manual` 改成走 `eval_no_machine_check`——那会让
所有历史 `tasks.evidence.yaml` 立刻 BROKEN。

`run_specs` 的计数也从三态改成四态（MAPPED / no_machine_check / BROKEN / UNMAPPED），
并加了一条**自洽校验**：`sum(counts) != len(reqs)` 即 FAIL。
理由：计数对不上说明解析与映射键之间有错位，这时候任何百分比都不可信，
不能让它静默漂移。

### C. 补 A 档（有现成验证器）→ MAPPED 从 21 升到 40

每条 note 都写两件事：**覆盖什么**（具体到测试函数名 / 用例 ID / 实测值）
与**不覆盖什么**。举三条为例：

- `conversation-storage#归属契约 [L0]` → `pytest_collects test_owner_scope.py`（14 条）。
  note 逐个点名对应 5 个 Scenario 的测试函数，并如实写「不覆盖
  `rejected_reason = not_owner` 这个字段值——测试断言了 404，没断言审计日志记的是哪个 reason」。
- `metric-governance#24 个指标的范围 [L1]` → `sql SELECT COUNT(*) FROM meta.metric_info`，expect 24。
  note 明确写「**刻意不断言启用/停用条数**——基线自己说那是数据的函数，不是设计常量，
  写进契约会随数据变化过期」。
- `sql-security#行数上限` → `pytest_collects test_sql_guard.py`。
  note 点出三条用例精确对应两个 Scenario，并给出实现位置 `sql_guard.py:169 ensure_limit(cap=1000)`。

**用了新判据 `sql`（直查库）7 条**，这是本文件里最强的判据——它断言的是库里的
真实状态，不是字面。实测确认可用的 6 个取值：`metric_info` 列数 12、总数 24、
`table_info` 总数 10、停用缺 reason 数 0、`role` 越界数 0、`formula` 短别名数 0。

⚠️ 踩到一个坑必须记下来：`eval_sql` 连的是 **`db_chat`（chat 库）**，
不是 meta/dw。所以查 meta 表必须写**全限定名** `meta.metric_info`；
写裸 `metric_info` 会得到 `Table 'chat.metric_info' doesn't exist` 而变成 BROKEN，
且报错信息容易被误读成「表没了」。已在文件头与相关条目两处写清。

### D. C 档 15 条用 `no_machine_check` 显式标记

每条 `reason` 都说清属于三类里的哪一类，并且**把缺口写进 reason 里**，不只写「做不了」。
三个例子：

- `metric-governance#重建幂等` → 「需真实外部条件：要连续跑两次完整重建再比对
  meta 四表计数与 Qdrant 点数，依赖 MySQL + Qdrant + Embedding 三者同时可用，
  单次约数分钟；且重建本身会 truncate，在并发开发环境下跑它是破坏性的」。
- `metric-governance#口径变更流程 [L0]` → 「流程约束：七步跨 4 个系统、
  无单一代码路径可触发，机械验证只能看到『version 有没有 +1』这一个末梢」。
- `sql-security#SQL 清洗与提取契约` → 这条本来想算 A 档，查完发现
  `strip_markdown_fence` / `strip_sql_comments` / `extract_sql` / `is_readonly_sql`
  四个函数**零单测**（`grep tests/` 全无命中）。用 `file_contains` 指向函数定义
  等于什么也没证明，故降为 `no_machine_check` 并如实写「属真欠账」。

### E. 修 6 条假映射（逐条）

| # | 条目 | 原判据 | 问题 | 处置 |
|---|---|---|---|---|
| 1 | `query-api#验收标准（基线）` | `manual` | 有归属、无判据，却算 MAPPED | → `no_machine_check`，reason 说清是「纯结构条目」 |
| 2 | `sse-protocol#验收标准（基线）` | `manual` | 同上 | 同上 |
| 3 | `org-scope-auth#验收标准` | `manual` | 同上；且把两个缺口（10 条越权用例实际只有 5 条、无未授权列的审计断言）写进 reason | 同上 |
| 4 | `org-scope-auth#与其它基线的关系` | `manual` | 同上（纯文档性依赖表） | 同上 |
| 5 | `sse-protocol#核心字段 [L0]` | `file_contains useSSE.ts` 查 `"四字段互斥"` | **查到的是注释**。注释改成白话它就红，字段真被混装它反而绿 | → `no_machine_check` |
| 6 | `sse-protocol#文案 [L2]` | `file_contains useSSE.ts` 查 `"text: data.stage"` | 它证明「stage 被塞进 text 字段」，需求是「前端不得用文案做逻辑分支」。两件事不同，前者推不出后者 | → `no_machine_check` |

第 5、6 条都**认真找过替代验证器**，结论是找不到：

- 换 `test_query_endpoint.py`（8 条）也不行：那 8 条只断言 `data: {"result"` 帧出现、
  401 无字节、clarify 到客户端，「四字段互斥」没有一条断言。要机械验证须解析每个
  chunk 的键集合并断言 `|keys| == 1`，但 SSE 帧在 pytest 里按块到达，
  写出来的断言会依赖 chunk 时序（进程内测不到，写了是假通过）。
- 「文案不得做逻辑分支」是**否定性**要求，机械验证等于遍历全部前端代码找
  `if (stage ===` 之类，改个变量名就误报。

⚠️ 没有因为「原来就有」就留着。这是本次改动最重要的一条纪律。

### F. B 档 8 条**保持 UNMAPPED**（刻意不补）

`conversation-storage#存储位置` / `#前端契约`、
`retrieval-contract#三路召回参数` / `#三路缺一不可` / `#融合规则`、
`semantic-slots` 全部 3 条。

这 8 条**本来可以登记**——字面都查得到（`dwx_thread_id`、`score_threshold: float = 0.6`、
`召回失败，已跳过` 我都实测确认过存在）。**但刻意没登记**，理由写进了 yaml 的区块注释：

> 这正是三态化要守住的线：**有字面可查** ≠ **有需求可证**。

逐条理由：

- **存储位置**：可以写 `SELECT COUNT(*) FROM information_schema.tables ...` 得 2，
  但那证明「表在」，需求要的是「读写只落 chat 库、不往 meta/dw 写」。
  用「表存在」冒充「不跨库写」，就是本次要消灭的那种假映射。
- **前端契约**：`dwx_thread_id` 是纯字面；`abort` 顺序（先 abort 再恢复）前端零测试
  （`find` 无 `*.test.*` / `*.spec.*`）。
- **三路召回参数**：一个 `file_contains` 只能锁三个值里的一个（0.6/5、0.6/20、0.6/5），
  且需求要求的是「参数漂移时可追溯」——那是流程。
- **三路缺一不可**：`召回失败，已跳过` 证明「写了这句日志」，需求要的是
  「一路挂掉时另两路照常返回」，没有任何测试做过这种注入。
- **融合规则**：三路结果互不覆盖需要一个能同时喂三路的集成测试，现在没有。
- **semantic-slots 3 条**：`detect_org`（5 Scenario）与 `detect_time`（4 Scenario）
  是**纯函数、零单测**（`grep -rn "detect_org\|detect_time" tests/` 零命中）。
  最容易测却没测——这是最该尽快补的欠账。

写了占位条目会变成「有映射」，反而抹掉欠账的可见性。**UNMAPPED 必须能表示「真欠账」。**

### G. 记两条待升级项（`roadmap/11`）

1. **需求映射 B 档 8 条**：逐条列出、给出「`detect_org` / `detect_time` 是纯函数零单测」
   这个关键事实、估 3.5 天（前端 1 天是大头）、给优先级建议「先补那两个纯函数，半天能做完」。
2. **两份需求登记表不同步**：`L0_MAP`（`check_contracts.py:41-54`）与
   `spec_verifiers.yaml` 各写一遍。本次把 `终止帧不变式` 补进了 yaml（对齐了这一条），
   但机制仍在。触发条件写「出现第三次不同步时合并」，并给了合并方案与「别现在做」的理由。

顺手修了 `check_contracts.py:759` 一句过期提示：原写「UNMAPPED 不致命，
由 `spec-traceability` 补齐」——那个变更早已归档，改成「是真欠账，见 roadmap/11」。

## 明确不做

- **不动 `app/` 下任何代码**。本变更只动 yaml + 校验脚本 + 文档。
  判据本身有错该改测试或实现，那是另一个变更的事。
- **不补 B 档**，也不写占位条目（理由见 F）。
- **不改 `manual` 的运行时行为**（不让它走 `eval_no_machine_check`），
  否则历史 `tasks.evidence.yaml` 会集体 BROKEN。
- **不合并两份登记表**（理由见 G.2）。
- **不动基线正文**。`metric-governance#验收标准` 里「启用 = 20、停用 = 4」已过期
  （实际 17/7，2026-12-16 停用了 yoy / sssg / closure_rate），本次只在 reason 里
  指出这件事，**不改基线**——改它是另一件事，且会牵动 `check_contracts` 的数字校验。

## 结果（实测）

```
── 需求级映射：openspec/specs ──
基线 Requirement 共 69 条；已登记映射 66 条

  MAPPED     40 条  （有机械判据且当前成立）
  no_chk     21 条  （显式声明无机械验证，见下）
  BROKEN      0 条
  UNMAPPED    8 条

  合计 69 条 = MAPPED 40 + no_machine_check 21 + UNMAPPED 8（BROKEN 0 不计入）

[check_evidence] PASS（无 BROKEN；MAPPED 40 / no_machine_check 21 / UNMAPPED 8 条待补齐）
```

数字自洽：69 = 40 + 21 + 8。
其中 MAPPED 40 = 19 条原有真映射（25 − 6 条假映射）+ 21 条 A 档新增；
`no_machine_check` 21 = 4 条原 `manual` + 2 条原假 `file_contains` + 15 条 C 档。

判据类型分布：`file_contains` 20 / `no_machine_check` 20 / `pytest_collects` 14 /
`sql` 7。**`sql` 那 7 条是新增的最强判据**——它们断言库里的真实状态。

## 风险评估

| 风险 | 判断 |
|---|---|
| 把「无法验证」当成了「可以不验证」 | **这是本设计最大的风险，且是真实的**。`no_machine_check` 让 21 条从「没登记」变成「登记了、但有理由」，很容易被读成「已经处理完了」。缓解：① 它单独计数、单独打印明细，**不并入 MAPPED**；② 每条 reason 里都写了具体缺口，不只写「做不了」；③ 40 条与 21 条分列，任何人都能一眼看出「真正有判据的是 40 条」。但这层缓解依赖读者看两列，不能只读总数。 |
| `sql` 判据让 `--specs` 依赖数据库 | 真实代价。7 条 `sql` 让 `check_evidence --specs` 从「纯静态」变成需要 meta 库可连。库不可用时这 7 条会 BROKEN（报具体连接错误，不会静默通过）。判断：可接受——探针⑦ 本来就要跑 `--specs`，而 meta 库是开发环境必备；且这是唯一能证明「库里真的有 24 个指标」的手段。若将来需要纯静态跑，把这 7 条降回 `file_contains` 即可（但强度会掉）。 |
| `reason` 长度阈值 20 字是拍出来的 | 承认。它挡住的是「无」「做不了」这类占位，挡不住「这句话我说不清所以随便写满 20 字」。缓解：yaml 文件头把三类情形写死，review 时按类核对。真正的质量靠 review，不靠字符数。 |
| 8 条 UNMAPPED 会长期存在 | 是刻意的。但需要防「长期没人管」——已写进 `roadmap/11` 待升级项并给了优先级建议。风险是它被当成「已完成」的余数。 |
| 分母改动牵动了 `check_contracts` 数字校验 | 实测过：`[6/7] 文档数字一致 OK（12 组）`。`check_contracts` 校验的是它自己列出的 12 组数字，`25/68` 不在其中，故无联动。 |

## 已知局限

1. **`pytest_collects` 仍然极弱**：只 `--collect-only` 数条数，**不执行**，
   测试里断言什么它完全不看。14 条用它，是整个文件里最弱的一类。
   本次没有给 `check_evidence.py` 加「跑测试」的能力（那会让 `--specs` 从秒级变成分钟级，
   且需要 LLM/DB 等外部依赖）——这是刻意的，但必须知道这 14 条的绿灯含义很浅。
2. **`file_contains` 20 条同样只证字面**。本次已尽量让 note 写清「不覆盖什么」，
   但字面命中与行为正确之间永远有距离。
3. **基线正文里的过期数字没改**（`metric-governance#验收标准` 的 20/4）。
4. **没有加自适应校验**：如果有人把某条 `no_machine_check` 改回 `file_contains` 指向
   一个无关文件，机制照样绿。这类错误只能靠 review。
5. **本次没有验证「40 条判据都是对的」**——只验证了「40 条判据现在成立」。
   两者不同：判据可以成立却答错需求（那正是 6 条假映射的旧病）。
   靠 note 里的「不覆盖什么」缓解，不能消除。
