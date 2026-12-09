# 执行进度：baseline-v2（T1–T15）

> 执行者：WorkBuddy（实现方）　执行日期：2026-12-09
> 范围：只改 `openspec/**` 与 `AGENTS.md`；`app/**`、`frontend/**`、`eval/**` 零改动。
> 结论：**T1–T9 完成且验收通过；T10 有 2 处不符预期，已停下报告（未自行处置）。**
> R1 增补：**T11–T14 完成，四条验收全部达到**；T10 按 R1 修订命令复跑，见文末「R1 修订」。
> R2 增补：R1-1/R1-2/R1-3 由 **T15** 清理，见文末「T15」。

---

## T1 project.md 改造

- 改动：`project.md:6`（v2 版本行）、`:15-19`（§1.0 业务规模）、`:41-55`（八条铁律索引表）、`:62`（A3 例外）、`:64-72`（新增约束 L：L4/L5/K1）、`:97-104`（约束 D → 约束 L6）、`:109-111`（E2 改为 L0/L1 分级）；另 E1/E3 由列表项降为普通段落（使「八条」计数名副其实）
- 命令：`(Select-String -Path openspec\project.md -Pattern '^\- \*\*[LAEK]\d').Count`
- 输出：`8`
- 命令：`Select-String -Path openspec\project.md -Pattern '13 节点固定'`
- 输出：`0 命中`
- 命令：`Select-String -Path openspec\project.md -Pattern 'L6|L4|L5'`
- 输出：`L4=2 / L5=2 / L6=2`
- 结果：符合

## T2 sse-protocol.md 改造

- 改动：`sse-protocol.md:5`（版本行）、`:14`（标题改 `[L0]`）、`:30-36`（`[L1]` 登记表）、`:38-40`（`[L2]` 文案）、`:48`（忽略未知字段）、`:57-58`（验收加两条）
- 命令：`Select-String -Path openspec\specs\sse-protocol.md -Pattern '\[L0\]|\[L1\]|\[L2\]'`
- 输出：`L0=1 / L1=1 / L2=1`
- 命令：`Select-String -Path openspec\specs\sse-protocol.md -Pattern '不可增删'`
- 输出：`0`
- 命令：`Select-String -Path openspec\specs\sse-protocol.md -Pattern '忽略未知字段'`
- 输出：`2`
- 结果：符合

## T3 query-api.md 改造

- 改动：`query-api.md:12-15`（新增 `[L0]` 鉴权契约，status: 待实现（M1））、`:23`（请求体加 `scope` 行）、`:52-56`（跨域整段替换为 `[L2]` 仅本地调试）
- 命令：`Select-String -Path openspec\specs\query-api.md -Pattern 'Authorization'`
- 输出：`1`
- 命令：`Select-String -Path openspec\specs\query-api.md -Pattern '待实现（M1）'`
- 输出：`1`
- 命令：`Select-String -Path openspec\specs\query-api.md -Pattern '仅限本地开发'`
- 输出：`1`
- 结果：符合（但见「偏差 D4」：`:58` 的旧验收项与新 L2 段冲突，未擅改）

## T4 sql-security.md 改造

- 改动：`sql-security.md:4`（v2 版本行）、`:6`（"三道防线"→"四道防线"，并按 design §2 标注 `[L0]`）、`:13`（第四道：辖域注入）、`:47-48`（验收加两条）；`:36` 移除悬空的「约束 L4」引用（见偏差 D3）
- 命令：`Select-String -Path openspec\specs\sql-security.md -Pattern '辖域注入'`
- 输出：`1`
- 命令：`Select-String -Path openspec\specs\sql-security.md -Pattern '四道|第四道'`
- 输出：`2`
- 结果：符合

## T5 conversation-storage.md 改造

- 改动：`conversation-storage.md:10`（表契约加 `owner_id`）、`:14-17`（新增 `[L0]` 归属契约，status: 待实现 M1）、`:38`（已知限制补 DECIMAL/isNumeric 条）
- 命令：`Select-String -Path openspec\specs\conversation-storage.md -Pattern 'owner_id'`
- 输出：`3`
- 命令：`Select-String -Path openspec\specs\conversation-storage.md -Pattern '归属契约'`
- 输出：`1`
- 命令：`Select-String -Path openspec\specs\conversation-storage.md -Pattern 'isNumeric'`
- 输出：`1`
- 结果：符合

## T6 org-scope-auth 落地

- 改动：新建 `openspec/specs/org-scope-auth.md`，由 `changes/baseline-v2/specs/` 原样复制（`cmp` 逐字节一致），99 行
- 命令：`Test-Path openspec\specs\org-scope-auth.md`
- 输出：`True`
- 命令：`(Select-String -Path openspec\specs\org-scope-auth.md -Pattern '^\| \d+ \|').Count`
- 输出：`10`
- 结果：符合

## T7 metric-governance 落地

- 改动：新建 `openspec/specs/metric-governance.md`，原样复制（`cmp` 一致），110 行
- 命令：`Test-Path openspec\specs\metric-governance.md`
- 输出：`True`
- 命令：`Select-String -Path openspec\specs\metric-governance.md -Pattern 'enabled' | Measure-Object`
- 输出：`Count = 4`
- 结果：符合

## T8 AGENTS.md 同步

- 改动：`AGENTS.md:12-20`（五条铁律 → 八条铁律，编号与 project.md 一致：A1/A2/A3/L4/L5/E2/E4/K1）、`:27`（禁止清单首条改为 L0/L1 表述）、`:55`（13 节点固定 → add_node / manifest 表述）、`:7`（"5 类铁律"→"边界与铁律"）
- 命令：`Select-String -Path AGENTS.md -Pattern '八条铁律'`
- 输出：`1`
- 命令：`Select-String -Path AGENTS.md -Pattern '13 节点'`
- 输出：`0`
- 命令：`Select-String -Path AGENTS.md -Pattern 'L0'`
- 输出：`2`
- 结果：符合

## T9 config.yaml 同步

- 改动：`config.yaml:17`（工作流 → add_node / manifest）、`:18`（新增 L4 辖域）、`:19`（新增 L5 口径）、`:20`（SSE 改 L0/L1 分级）
- 命令：`Select-String -Path openspec\config.yaml -Pattern '辖域' | Measure-Object`
- 输出：`Count = 1`
- 命令：`Select-String -Path openspec\config.yaml -Pattern '13 节点'`
- 输出：`0`
- 结果：符合

## T10 自查与证据包

- 改动：无（只跑验收；评测生成的 JSON 已删除，避免污染 git status）
- 命令 1：`git status --short`
- 输出：见下方「证据包 · 1」
- 结果：**不符预期** —— 我的改动只有 openspec/ 与 AGENTS.md，但工作区还存在 4 项**非本次产生**的未跟踪文件（见偏差 D1）
- 命令 2：`(Select-String -Path openspec\project.md -Pattern '^\- \*\*[LAEK]\d').Count`
- 输出：`8`
- 结果：符合
- 命令 3：`Get-ChildItem openspec -Recurse -Filter *.md | Where FullName -notmatch 'archive' | Select-String -Pattern '不可增删|13 节点固定'`
- 输出：13 处命中，**全部位于 `openspec/changes/baseline-v2/` 与 `openspec/roadmap/`**（基线文件 0 命中）
- 结果：**不符预期** —— 检查范围过宽（见偏差 D2）
- 命令 4：`uv run --env-file data-lx-agent\.env python data-lx-agent\eval\run_eval.py --limit 5`
- 输出：`0/5`，全部 `Table 'dw.dim_region' doesn't exist`
- 结果：**不符预期** —— dw 库已被 M0 链式改造重建（见偏差 D5）

---

# 证据包汇总

## 1 `git status --short`

```
 M AGENTS.md
 M openspec/config.yaml
 M openspec/project.md
 M openspec/specs/conversation-storage.md
 M openspec/specs/query-api.md
 M openspec/specs/sql-security.md
 M openspec/specs/sse-protocol.md
?? data-lx-agent/app/scripts/check_seed_data.py
?? data-lx-agent/app/scripts/init_chain_tables.py
?? data-lx-agent/app/scripts/seed_chain_data.py
?? data-lx-agent/data/
?? openspec/changes/baseline-v2/
?? openspec/roadmap/
?? openspec/specs/metric-governance.md
?? openspec/specs/org-scope-auth.md
```

按范围过滤（`git status --short -- openspec AGENTS.md`）：

```
 M AGENTS.md
 M openspec/config.yaml
 M openspec/project.md
 M openspec/specs/conversation-storage.md
 M openspec/specs/query-api.md
 M openspec/specs/sql-security.md
 M openspec/specs/sse-protocol.md
?? openspec/changes/baseline-v2/
?? openspec/roadmap/
?? openspec/specs/metric-governance.md
?? openspec/specs/org-scope-auth.md
```

## 2 八条铁律计数

```
COUNT_LAEK=8
```

## 3 残留表述检查

```
E:\学习\智数\openspec\changes\baseline-v2\design.md:53 / :273 / :275 / :277 / :279
E:\学习\智数\openspec\changes\baseline-v2\proposal.md:19 / :95 / :96
E:\学习\智数\openspec\changes\baseline-v2\tasks.md:28 / :43 / :165 / :178
E:\学习\智数\openspec\roadmap\00-索引与合规.md:56
E:\学习\智数\openspec\roadmap\02-现状评估与目标架构.md:159
E:\学习\智数\openspec\roadmap\05-简历映射与改写.md:154
E:\学习\智数\openspec\roadmap\09-规范升级方案-v2.md:15 / :77
```

基线文件范围内复检（`Select-String -Path openspec\project.md, openspec\config.yaml, openspec\specs\*.md`）：

```
NO_MATCH_IN_BASELINE
```

## 4 评测冒烟

```
[FAIL] F1 华东区2025年的销售额是多少？ (0.0s) gold_sql 执行失败:
       (1146, "Table 'dw.dim_region' doesn't exist")
[FAIL] F2 ... F5 同上
总准确率 0/5 = 0.0%
```

`SHOW TABLES FROM dw`（当前实际 14 张）：

```
ads_store_month, ads_store_week, dim_channel, dim_date, dim_member, dim_org,
dim_product, dim_store, dws_store_cate_day, dws_store_day, fact_order,
fact_order_line, fact_target, snapshot_inventory
```

---

# 偏差与阻塞（需评审裁定，未自行处置）

## D1 · `git status` 出现 4 项非本次产生的未跟踪文件

`data-lx-agent/app/scripts/{check_seed_data,init_chain_tables,seed_chain_data}.py` 与 `data-lx-agent/data/`。
这三支脚本与 `data/` 属 M0 链式改造产物，本次任务开始前即存在（我全程只读 `openspec/**` 与 `AGENTS.md`，未创建任何 `app/**` 文件）。
**DoD 2「git status 只应出现 openspec/ 与 AGENTS.md」在当前工作区状态下无法按字面满足**——除非删除或暂存他人未提交的工作，我不会做。

## D2 · T10 命令 3 的检查范围过宽

命令扫描 `openspec -Recurse` 并只排除 `archive`，因此必然命中本变更自己的 `proposal/design/tasks`（它们本就在描述「13 节点固定」这个冲突）与 `roadmap/`（框架文档）。**任何实现都不可能让这条命令零输出**。
建议把范围收窄为基线文件：`openspec\project.md`、`openspec\config.yaml`、`openspec\specs\*.md`——该范围内已确认 `NO_MATCH_IN_BASELINE`。

## D3 · 「约束 L4」编号冲突

`sql-security.md` 原文引用「重试上限 3 次，约束 L4」，而 v1 的 L4 指重试上限；v2 中 L4 已被 design 指定为「辖域强制」。为消除悬空引用，我只把该括号改成「（重试上限 3 次）」，未改任何行为描述；同时在 `project.md` 约束 L6 段补回「validate_sql 失败走 correct_sql 回环，重试上限 3 次」以免这条规则失传。
**请确认重试上限在 v2 中应挂在哪个编号下。**

## D4 · query-api.md 内部矛盾（未擅改）

`:52-56` 已按 design 把跨域降为 `[L2]`「仅本地开发」，但 `:58` 的验收项仍写着「CORS 允许跨域，file:// 页面可访问」。二者语义冲突。design 未覆盖该验收项，故保持原样，请裁定是否改为「本地开发放行；生产按白名单」。

## D5 · 评测冒烟失败：dw 库已被重建为链式模型

`dw` 现有 14 张表（`dim_org`/`dim_member`/`dws_*`/`ads_*`…），v1/v2 用例依赖的 `dim_region`、`dim_customer` 已不存在，因此 `--limit 5` 全 FAIL。
这是**环境/数据状态变化**（M0 链式改造），不是本次文档变更引起的；修复它必须改 `app/**` 或重建数据，均在本变更禁区内。
**DoD 7「评测结果与 B0 前一致」在当前库状态下不可验证**，需先在链式模型上重建评测集（属 `eval-chain`），或回滚 dw 到零售版。

## D6 · 编号体系：未采用「L1–L7 + K1」

T8 括注要求「编号与 project.md 一致（L1–L7 + K1）」，但 design §5.1 的引用片段保留 `A3`/`E2` 标签，且 tasks 禁止清单第 4 条禁止「自行调整编号」。
折中：两文件统一使用 **8 条** 编号 `A1 / A2 / A3 / L4 / L5 / E2 / E4 / K1`（project.md 索引表 + AGENTS 列表完全一致），L6 作为工程约束单列。未做 A→L 的重编号。
若确需 L1–L7，请明示——那是一次全量重编号，会与历史 change 的引用失联。

## D7 · proposal 的「辖域回显」未被 design 覆盖

proposal §2.1 要求 query-api「增加辖域回显」，design §5.3 只给了鉴权、`scope` 入参、跨域三处，未定义回显字段（且回显需新增 SSE L1 字段并登记，与「登记表当前为空」冲突）。故未实现，请补充设计后再落地。

## D8 · proposal 验收 #5（每份 spec 标 L0/L1/L2）只能部分满足

现状：`conversation-storage`(1) / `org-scope-auth`(3) / `query-api`(2) / `sql-security`(1) / `sse-protocol`(3) 含分级标注；**`metric-governance` 为 0**。
原因是 T7 明确要求「内容原样取」，而该文件由评审方撰写，本身不含 `[L0]/[L1]/[L2]` 标记；给它注入标记会破坏逐字节一致（`cmp` 已验证一致）。
二者不可兼得，我选择遵守更具体的「原样取」。请裁定：是保留原样（在 verification 里注明该 spec 的编号以 L1 默认处理），还是允许我在其 3 处契约块前加标记并重新同步。

---

# R1 修订（T11–T14 + T10 命令修订）

> 依据：`review-r1.md` §4（T10 命令收窄）与 §5（T11–T14 补充卡）。
> 范围不变：只改 `openspec/**` 与 `AGENTS.md`；`app/`、`eval/`、`frontend/` 一行未动。
> 结论：**四张卡的命令全部执行、验收指标全部达到**；但 T10-③ 若照抄 R1 命令会「假通过」，修正写法后暴露 2 处残留（见 R1-1、R1-4）。**未自行处置。**

## T11 · query-api 旧验收项（D4）

- 改动：`openspec/specs/query-api.md:58`（仅此一行）
- 改前：`- [ ] CORS 允许跨域，file:// 页面可访问`
- 改后：`- [ ] 本地调试允许跨域；生产必须白名单（见跨域节 [L2]）`
- 命令：`Select-String -Path openspec\specs\query-api.md -Pattern 'CORS 允许跨域'`
- 输出：
```
（无输出）
[CORS_MATCHES=0]
```
- 命令：`sed -n '53,59p' openspec/specs/query-api.md`
- 输出：
```
## 验收标准（基线）

- [ ] `POST /api/query` 返回 text/event-stream
- [ ] QuerySchema 校验 query + thread_id 非空
- [ ] thread_id 相同请求共享历史，不同互不干扰
- [ ] 本地调试允许跨域；生产必须白名单（见跨域节 [L2]）
- [ ] lifespan 统一 init/close，request_id 注入日志
```
- 结果：**符合**（0 命中；其余验收项未动）

## T12 · project.md 编号改名（D6）

- 改动（5 项 / 6 行）：`:48` `**L4**`→`**P1**`、`:49` `**L5**`→`**P2**`、`:54` 索引注 `约束 L6`→`约束 D`、`:66` `**L4（辖域强制）**`→`**P1（辖域强制）**`、`:68` `**L5（口径唯一）**`→`**P2（口径唯一）**`、`:97` 标题 `### 约束 L6 ·`→`### 约束 D ·`
- 命令：`Select-String -Path openspec\project.md -Pattern '约束 L[4-7]'`
- 输出：`[约束L[4-7]=0]`
- 命令：`(Select-String -Path openspec\project.md -Pattern '^\- \*\*(A|P|E|K)\d').Count`
- 输出：`[铁律条目=8]`
- 命令：`Select-String -Path openspec\project.md -Pattern 'P1|P2'`
- 输出：
```
[T12] P1P2=4
  48: | 4 | **P1** | 查询必须注入组织辖域，注入失败即拒绝 | §2.2 |
  49: | 5 | **P2** | 指标只能取自 `metric_info` 且 `enabled = true` | §2.2 |
  66: - **P1（辖域强制）**：任何数据查询必须注入组织辖域谓词（`org_path` 前缀）；
  68: - **P2（口径唯一）**：指标只能取自 `meta_info.metric_info` 且 `enabled = true`；
```
- 索引表实际顺序：`A1 → A2 → A3 → P1 → P2 → E2 → E4 → K1`（8 行）
- 结果：**符合**（未做全量重编号；仅这 5 项）

## T13 · AGENTS.md + config.yaml 同步（D6）

- 改动：`AGENTS.md:16`（`**L4**`→`**P1**`）、`:17`（`**L5**`→`**P2**`）、`:25`（工作流段新增「节点集合以 `add_node` / `graph-manifest.yaml` 为准（约束 D）。」）；`openspec/config.yaml:17`（工作流一条补「（约束 D）」）、`:18`（`（L4）`→`（P1）`）、`:19`（`（L5）`→`（P2）`）
- 命令：`Select-String -Path AGENTS.md,openspec\config.yaml -Pattern 'L4|L5'`
- 输出：`[L4L5=0]`
- 命令：`Select-String -Path AGENTS.md -Pattern 'P1|P2'`
- 输出：`[AGENTS_P1P2=2]`（`:16` `**P1**`、`:17` `**P2**`）
- 命令：`Select-String -Path AGENTS.md -Pattern 'P1|P2|约束 D'`（摘录）
```
AGENTS:16: 4. **P1** 任何查询必须注入组织辖域（`org_path` 前缀），注入失败即拒绝
AGENTS:17: 5. **P2** 指标只能取自 `metric_info` 且 `enabled = true`，禁止在提示词或代码里硬编码口径
AGENTS:25: 节点集合以 `add_node` / `graph-manifest.yaml` 为准（约束 D）。
config:17: - Agent 工作流以 add_node / graph-manifest.yaml 为准（约束 D），顺序不变量固定（节点可增删，但必须走变更并同步 manifest）。
config:18: - 查询必须注入组织辖域（P1）：身份由 Authorization 解出，注入失败即拒绝，不得降级放行。
config:19: - 指标只能取 enabled（P2）：口径唯一来源为 meta.metric_info，禁止在提示词或代码里硬编码口径。
```
- 结果：**符合**

## T14 · metric-governance 补分级标注（D8）

- 改动：只在这 5 个标题行尾追加标注，正文一行未动——
  `:8` `## 1. 唯一来源 [L0]`、`:23` `## 2. 指标条目结构（M0-5 后生效） [L1]`、
  `:48` `## 3. 24 个指标的范围 [L1]`、`:66` `## 4. 口径变更流程 [L0]`、`:82` `## 5. 口径正确性的证明方式 [L0]`
- 同步：`cp` 覆盖 `openspec/changes/baseline-v2/specs/metric-governance.md`，`cmp` 返回 0（逐字节一致）
- 命令：`Select-String -Path openspec\specs\metric-governance.md -Pattern '\[L0\]|\[L1\]'`
- 输出：
```
[T14] L0L1=5
  8: ## 1. 唯一来源 [L0]
  23: ## 2. 指标条目结构（M0-5 后生效） [L1]
  48: ## 3. 24 个指标的范围 [L1]
  66: ## 4. 口径变更流程 [L0]
  82: ## 5. 口径正确性的证明方式 [L0]
```
- 命令：`wc -l openspec/specs/metric-governance.md`（改前 / 改后）
- 输出：`110` / `110`（**Δ=0**）
- 命令：`git diff --stat`
- 输出：**空** —— 该文件在本变更中仍是未跟踪文件（`?? openspec/specs/metric-governance.md`），`git diff` / `git diff --stat` 都不显示未跟踪文件。行数变化改由 `wc -l` 提供（110→110）。
- 结果：**符合**（≥5 命中；行数 Δ=0；两副本一致）

## T10 · 命令修订后复跑（D2 / D5）

- 改动：无（只跑验收）
- 命令 ①：`git status --short`
- 输出：
```
 M AGENTS.md
 M openspec/config.yaml
 M openspec/project.md
 M openspec/specs/conversation-storage.md
 M openspec/specs/query-api.md
 M openspec/specs/sql-security.md
 M openspec/specs/sse-protocol.md
?? data-lx-agent/app/scripts/check_seed_data.py
?? data-lx-agent/app/scripts/init_chain_tables.py
?? data-lx-agent/app/scripts/seed_chain_data.py
?? data-lx-agent/data/
?? openspec/changes/baseline-v2/
?? openspec/roadmap/
?? openspec/specs/metric-governance.md
?? openspec/specs/org-scope-auth.md
```
- 命令 ②：`(Select-String -Path openspec\project.md -Pattern '^\- \*\*(A|P|E|K)\d').Count`
- 输出：`8`
- 命令 ③（**R1 原样写法**）：
```
$baseline = @('openspec\project.md','openspec\config.yaml','AGENTS.md') + (Get-ChildItem openspec\specs -Filter *.md).FullName
$baseline | Select-String -Pattern '13 节点固定|不可增删|约束 L[4-7]'
```
- 输出：`PIPE_HITS=0`
- 命令 ③（**修正写法**：`-Path $baseline`）
- 输出：
```
PATH_HITS=2
metric-governance.md:3
org-scope-auth.md:3
```
- 命令 ④：`git diff --stat -- data-lx-agent/app data-lx-agent/eval`
- 输出：**空** → `APP_EVAL_DIFF=[]`
- 结果：①②④ 符合；**③ 见 R1-1 / R1-4**

---

# R1 新发现（未自行处置，请裁定）

## R1-1 · specs 内两处「约束 L4 / L5」成为悬空引用

- `openspec/specs/metric-governance.md:3`：`> 版本 v2 · 新增基线。落地 project.md 约束 L5（口径唯一）。`
- `openspec/specs/org-scope-auth.md:3`：`> 版本 v2 · 新增基线。落地 project.md 约束 L4（辖域强制）。`
- T12 把 L4/L5 改名为 P1/P2 后，这两句指向的编号在 `project.md` 中已不存在；T10-③（修正写法）因此命中 2 处，不满足「0 命中」。
- **为什么没改**：T14 明确「只加分级标注、不改文字」，`metric-governance.md` 第 3 行属正文；`org-scope-auth.md` 没有任何卡覆盖。两者都在「别扩大范围」界外。
- **建议**：加 T15，只把这两句的括注改成 `约束 P2（口径唯一）` / `约束 P1（辖域强制）`（或去掉编号只留约束名）；改完 `cmp` 重新同步变更内副本。

## R1-2 · `project.md:55` 的「新增 L 段」表述失效

- 原文：`> 编号沿用 v1 的 A/E/K 体系并新增 L 段，未做重编号，以便历史 change 可追溯。`
- 改名后新增的是 **P 段**，已无 L 段。此句不在 T12 五项之内，正则 `约束 L[4-7]` 也不命中（`L` 后无数字），故验收通过但语义不准。
- **为什么没改**：T12 限定「只改这五处」。

## R1-3 · `project.md:64` 章节标题仍为「约束 L」

- `### 约束 L · 辖域、口径与幂等（v2 新增）` 之下已是 `P1/P2/K1`，字母与条目不符。
- 正则 `约束 L[4-7]` 不命中（`L` 后是空格），故 T12 验收通过。
- **为什么没改**：同上，不在五项之内；改名需评审确认叫「约束 P」还是保留分组名。

## R1-4 · T10-③ 的命令写法会「假通过」

- `$baseline | Select-String -Pattern ...` 中，管道把**路径字符串本身**当作输入文本检索，不读文件内容，因此恒返回 0 命中。
- 实测同一组文件：管道写法 `PIPE_HITS=0`，`-Path $baseline` 写法 `PATH_HITS=2`（即 R1-1 的两行）。
- 已在 `tasks.md` T10 补注「必须用 `-Path $baseline`」。
- **影响面**：照抄管道写法的人都会得到「零残留」的假结论。建议后续自查命令统一用 `-Path`。

## R1-5 · 度量口径：PS 5.1 在这些文件上按行计数失真

- 四个文档均为 **LF-only**（`CR=0`）。`Get-Content` 对 LF-only 文件的 `Count` 不等于真实行数：`metric-governance.md` 实测 `wc -l`=110、`[System.IO.File]::ReadAllLines`=110，而 `(Get-Content ...).Count`=**94**；`Measure-Object -Line`（只数非空行）=72。
- 因此 T14 的「行数变化 ≤5」若用 `Get-Content` 度量会被误导（改前改后都显示 94）。本报告改用 `wc -l` / `ReadAllLines`：110 → 110。
- **建议**：后续行数验收统一用 `wc -l`（Git Bash）或 `[System.IO.File]::ReadAllLines(...).Count`，不要用 `Get-Content`。

---

# T15 · 清理编号残留（R1-1 / R1-2 / R1-3）

> 依据：R2 裁定 —— R1 报的 5 处全部成立，R1-4 是评审方命令缺陷（已修机制）。
> 范围：只改 4 处括注/标题 + 两份副本同步；正文措辞、八条铁律列表、`约束 D` 未动。

## 改动（4 处）

| # | 位置 | 改前 | 改后 |
|---|---|---|---|
| 1 | `openspec/specs/org-scope-auth.md:3` | `> 版本 v2 · 新增基线。落地 \`project.md\` 约束 L4（辖域强制）。` | `… 约束 P1（辖域强制）。` |
| 2 | `openspec/specs/metric-governance.md:3` | `> 版本 v2 · 新增基线。落地 \`project.md\` 约束 L5（口径唯一）。` | `… 约束 P2（口径唯一）。` |
| 3 | `openspec/project.md:55` | `… 并新增 L 段，未做重编号 …` | `… 并新增 P 段（P1/P2），未做重编号 …` |
| 4 | `openspec/project.md:64` | `### 约束 L · 辖域、口径与幂等（v2 新增）` | `### 约束 P · 辖域、口径与幂等（v2 新增）` |

- 同步：`cp` 覆盖 `openspec/changes/baseline-v2/specs/{org-scope-auth,metric-governance}.md`，`cmp` ×2 返回 0
- 行数（`wc -l`）：`org-scope-auth` 99、`metric-governance` 110（与改前一致）

## 验收（R2 指定三条，带阳性对照）

- 命令 ①（阳性对照）：
```powershell
(Select-String -Path openspec\changes\archive\lingxi-agent\specs\t13-recall-layer.md -Pattern '约束 L[4-7]' | Measure-Object).Count
```
- 输出：`4`（≥1 ✔；证明模式本身有效，不是恒 0 的假阴性）

- 命令 ②（阴性断言）：
```powershell
$files = @('openspec\project.md') + (Get-ChildItem openspec\specs -Filter *.md).FullName
(Select-String -Path $files -Pattern '约束 L[4-7]|新增 L 段' | Measure-Object).Count
```
- 输出：`0`

- 命令 ③（副本一致）：
```powershell
foreach($f in 'org-scope-auth.md','metric-governance.md'){ (Get-FileHash "openspec\specs\$f").Hash -eq (Get-FileHash "openspec\changes\baseline-v2\specs\$f").Hash }
```
- 输出：
```
True
True
```

- 回归复核（确认没碰其它东西）：
```
铁律条目 = 8
约束 D 命中 = 2（:54 索引注、:97 标题）
AGENTS.md + config.yaml 的 'L4|L5' = 0
```

- 结果：**符合**（①4 / ②0 / ③True,True；八条铁律与约束 D 未受影响）

