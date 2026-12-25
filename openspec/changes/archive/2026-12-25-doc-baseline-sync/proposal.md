## 说明

本变更是 2026-12-24 文档体检 72 处里的 **B 批**，10 处全部落在基线正文里。
基线不可手改，只能走 delta（MODIFIED）——所以本变更**不 skip_specs**：
它改的就是 specs 本身。

本文档是**补记体**。10 处过期不是「计划要修」，而是已经查实、位置与原文都
逐条核对过的既有偏差；本变更做的是把偏差纠正过来，并把证据写进 tasks.md。
所有数字均为 2026-12-24 实测值。

## Why

基线写的是**当时的实现**，实现已变，而基线不会自己跟上——它没有探针，
只有人读。这不是「文档落后」，是**契约在说谎**：读者按基线写代码或做审计，
会照着过期的事实做决定。

最直接的证据来自 `eval-contract` 自己。它第 23-25 行写着：

> 用例集会随覆盖缺口扩充（本文件曾把具体条数写进 Purpose 与正文，随即在
> 18 → 29 → 37 两次扩容后过期），把条数写进契约会让它每轮扩容后立即过期。

而它第 7 行的 Purpose 至今写着「定义 13 条护栏用例」——**同一份文件，
第 7 行犯的正是第 24 行警告过的错，且它自己已经从 13 涨到 42 了**。

同类「文件内自相矛盾」共 4 处：
- `metric-governance:144` 写「启用 = 20，停用 = 4」，同文件 `:77` 写「实际已变为 17 / 7」
- `org-scope-auth:79` 写「由元数据配置承载」，同节 `:85` 写「不得在代码里另立一份」，
  而实际就是代码常量 `COLUMN_SENSITIVITY`
- `org-scope-auth:149` 写「10 条越权用例」，同文件 `:119-123` 刚立过
  「本契约不记录覆盖数」
- `retrieval-contract:65` 写「单轮不得低于 12/13」，该容差已于 12-16 从
  `eval-contract` 删除，原文注明「该规则不得恢复」

**为什么现在修**：这 10 处已被 `TEMP-doc-audit.md` 逐条登记并核实，
是 B 批全部内容；再拖下去，下一轮体检会把它们当新发现重查一遍。

## What Changes

10 处，分布在 **7 份**基线：3 份各 2 处（`sse-protocol` / `metric-governance` /
`org-scope-auth`），4 份各 1 处（`eval-contract` / `query-api` /
`retrieval-contract` / `semantic-slots`）。任务标题写「3 份基线要改，5 份是 1 处」——
**按处数算是 3 + 4 = 7 份，不是 3 + 5 = 8 份**；原清单把「3 份改 2 处」与
「5 处各 1 处」混成了「5 份」，实际单处改动只有 4 份。此处按实测列：

| # | 基线 | 位置 | 改什么 |
|---|---|---|---|
| 1 | `sse-protocol` | `:35` 核心字段表 + `:42` 约束细则 | `sql` 帧来源加 `plan_analysis（固定模板）`；推送时机同步 |
| 2 | `sse-protocol` | `:62` 扩展字段登记表 | `clarify` 的前端降级改为「渲染中性提示条 + 列出 dropped」 |
| 3 | `eval-contract` | `:7` Purpose | 去掉「13 条」，改为「由 `eval/cases_chain.yaml` 定义（当前 42 条）」——**直改，见「铁律例外」节** |
| 4 | `metric-governance` | `:144` 验收标准 | 去掉「20 / 4」条数，只留「停用项有 `disabled_reason`」 |
| 5 | `metric-governance` | `:208` 元数据范围 | 「dw 的 10 张表」→「dw **14 张中的 10 张**」+ 4 张不入元数据的表名 |
| 6 | `org-scope-auth` | `:79` 列级投影裁剪 | 敏感级别承载位置：元数据配置 → 代码常量 `COLUMN_SENSITIVITY` |
| 7 | `org-scope-auth` | `:149` 验收标准 | 去掉「10 条」，改为「逐条形态有用例覆盖（不写条数）」 |
| 8 | `query-api` | `:72` 多轮对话契约 | MemorySaver 只存运行时 state；`chat_history` 唯一来源是 MySQL `chat` 库 |
| 9 | `retrieval-contract` | `:65` 变更规则 + `:71` Scenario | 删「12/13」容差，改为「非 known_fail 每轮全过」 |
| 10 | `semantic-slots` | `:52` Scenario | 「15 节点」→「节点集合（当前 18 个）」 |

**6 处是「删数字」而不是「换数字」**（#3 / #4 / #7 / #9，以及 #10 的写法改变）：
基线里写具体条数，下一轮扩容就再过期一次。删数字 + 指向唯一来源，是唯一
不会二次过期的写法。#5 例外，因为「dw 14 张」是**造数设计常量**，不是演进量。

## 明确不做

`sql-security:13` + `org-scope-auth:57` 的「四道防线顺序」**本批不动**。

基线写 `EXPLAIN → … → 辖域注入`，实际跑 `generate_sql → inject_scope → validate_sql`
（注入在校验**之前**）。这是「改契约」还是「改代码」的判断：

- 若认为「先注入再校验」更好（注入后的 SQL 才该被校验），那就改契约；
- 若认为「先校验再注入」更安全（脏 SQL 不该进注入器），那就要改代码顺序。

两条都说得通，**需 Owner 定**。本批动它等于替 Owner 做了架构决定。
已记入 `TEMP-doc-audit.md` 的「存疑」段，不勾选。

## 铁律例外：直改 `eval-contract:7` 的 Purpose 一行

`AGENTS.md` 禁止清单里有「直接改 `openspec/specs/` 基线（必须走变更）」。
本批对第 3 处**破例**：`openspec/specs/eval-contract/spec.md:7` 的 Purpose 那一行
由 Owner 直接手改，不经 delta。**Owner 批准**（2026-12-25 明确指示）。

三条理由，缺一条都不成立：

1. **delta 机制物理上改不到。** 该句在 `## Purpose` 段，不在 Requirement 里。
   实测（隔离仓库复现）：delta 写 `## Purpose` → archive 输出
   「⚠️ Warning: eval-contract - delta Purpose ignored; eval-contract already has
   one. Edit .../openspec/specs/eval-contract/spec.md directly to change it.」，
   归档后主 spec 的 Purpose **一字未变**；而 `openspec validate` 对此
   **完全静默**（无 error 无 warning）。也就是说：除了直改，没有第二条路。
2. **改的是一条已经错的陈述，不是新增契约语义。** 原文「13 条护栏用例」，
   实际 `eval/cases_chain.yaml` 已 42 条。这不是「把新规则写进基线」，
   是「把与事实不符的旧数字改对」——不产生任何新的 Requirement/Scenario，
   判据集合一个也没变。
3. **只有 1 行，且同时被本变更记录在案。** 改动范围是单行、单句；
   本 proposal 的 What Changes 第 3 条与 `TEMP-doc-audit.md` 的 B 段
   都登记了这次直改，可追溯。不是「悄悄改基线」。

**代价与边界**：这条先例一旦滥用，基线就退回「谁都能改」。所以同时约定——
Purpose 之外的任何段落，一律不得直改；Purpose 若出现第二处过期，
先考虑批量修一次并在 proposal 留档，而不是逐条破例。
两条教训已写进 `roadmap/11` 的「待升级项与触发条件」表。
