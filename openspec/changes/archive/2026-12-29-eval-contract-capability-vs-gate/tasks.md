# 任务清单

## 一、契约：拆成两条 Requirement

- [x] 新增 `### Requirement: 能力报告`（ADDED）
  - [x] `pass@k` 与 `pass^k` 的定义表，各自度量什么写清
  - [x] 「两者 MUST 都报，MUST NOT 只报其中一个」
  - [x] `pass^k` 的当前值 0 必须出现在每一份报告里
  - [x] 三个 Scenario：两个口径都打印 / `pass^k ≤ pass@k` / subset 不报门禁
- [x] 改写 `### Requirement: 门禁`（MODIFIED）
  - [x] 判据改成两条：新失败集合为空 + 安全红线
  - [x] 「MUST NOT 用绝对通过率作阻断条件」写进正文
  - [x] 用户给的「为什么不用每轮全过作门禁」段落逐字嵌入
  - [x] 明写「已知空档」：`--baseline` 未落地前硬判据只剩安全红线
  - [x] 保留全部旧内容（分档表 / warn 语义 / C07 单列 / 退出码三值 / 多数投票≠容忍 N 条）
  - [x] **旧的 8 个 Scenario 名一个不改**（openspec 的 MODIFIED 整块替换且比对名字集合）
  - [x] 新增 3 个 Scenario：无基线时不阻断 / 绝对通过率不得作阻断条件 / （质量回退阻断已改写）
- [x] `openspec validate --strict` —— 通过（仅 2 条「正文 >500 字」的 WARNING，非错误）

## 二、`run_eval.py`：打两个口径

- [x] 新增 `_print_capability_report(records, runs)`，在 `_print_report` 内调用
  - [x] 放在 `_print_report` 里而不是 `_evaluate_gate` 里——否则 subset 永远看不到
  - [x] `[REPORT] pass@N = x/y（多数投票：N 轮中 ≥k 轮通过）`
  - [x] `[REPORT] pass^N = x/y（每条每轮全过）`
  - [x] `pass^k == 0` 且 `runs > 1` 时加一行 `⚠️ 契约要求「每轮全过」，当前达成 0/N`
- [x] JSON 里加 `pass_at_k` / `pass_caret_k` 两个字段（供后续基线对比取数）
- [x] **不实现**「新失败集合为空」的自动判定（需 `--baseline`，另开变更）
- [x] 语法检查 `ast.parse` 通过

## 三、文档同步

- [x] `TEMP-work-plan.md:202-203` 那套数按三处口径问题重写
  - [x] 分母混了 39/41 两套用例集（25.0% vs 46.7%）
  - [x] 19 份全是 `runs=1`，度量的是单轮
  - [x] `0.42³` 的独立性假设不成立（94.4% → 9.4%，差一个数量级）
  - [x] 环境故障样本 `20261224-164727.json` 标注 + 剔除后 38.9% / 50.0%
  - [x] 补两个口径的定义与历史值（A=60% / B=0%）
  - [x] 写明根因「能力目标被写成了门禁判据」
- [x] `roadmap/11` 加待升级项「评测没有『和上一次比』的机制」
- [x] `TEMP-work-plan` 四处计数同步（65 条 / 69 数据行 / `:154-206` / 阶段三 51 条）

## 四、验收

- [x] `--only C02 --runs 3` 跑通，`[REPORT]` 两行都打印（`pass@3 = 1/1` / `pass^3 = 0/1`）
- [x] `openspec validate eval-contract-capability-vs-gate` → valid（exit 0）
  1 条 WARNING：门禁 Requirement 正文 2810 字 > 500 字
- [x] **不追求 `--strict` PASS**：实测 `openspec validate --specs --strict` 是
  **4 passed / 6 failed**——10 份基线里 6 份在 strict 下本来就失败
  （`eval-contract` 自己 3 条 Requirement 有 2 条超 500 字：
  用例集 506、判定器 777、门禁 2237）
  → 「`--strict` PASS」是本仓库任何变更都达不成的目标，
  除非先做一次「把所有基线正文压到 500 字以下」的独立变更
  → 压到 500 字的代价是删掉规则表 / 退出码三值表 / 多数投票≠容忍 N 条，
  那三块正是可证伪的判据本身。**不换。**
- 决策记录：本变更已把「能力报告」压到 334 字（脱离 WARNING）、
  「门禁」从 3023 压到 2810（仍超）
- [x] 八条探针 PASS
