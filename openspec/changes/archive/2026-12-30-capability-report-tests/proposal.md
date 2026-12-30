# `eval-contract#能力报告` 三个核心断言补测试：no_machine_check → MAPPED

## Why

`eval-contract#能力报告` 是 2026-12-29 的 `eval-contract-capability-vs-gate`
新增的 Requirement（基线 `openspec/specs/eval-contract/spec.md:376`）。
它的正文里有三条可证伪断言，登记时**三条全都没有测试守护**：

| # | 断言（契约原文） | 为什么最该有测试 |
|---|---|---|
| ① | 「两个口径都打印，MUST NOT 只报其中一个」 | 删掉 `print(pass^k)` 那行，当时 387 条测试**全绿**——这条契约的核心承诺没有任何东西看着 |
| ② | 「`pass^k ≤ pass@k` 恒成立，若 pass^k > pass@k 则报告无效」 | **纯数值不变式**，不依赖任何实现细节，是三条里最该机械化的一条，却零测试 |
| ③ | 「subset 运行不报门禁结论、标签须标明是子集」 | `--only` / `--limit` 一跑就会走的分支，零测试 |

因此该 Requirement 只能登记 `no_machine_check`（`spec_verifiers.yaml`），
待升级项写在 `roadmap/11:212`，修法与成本也写在那儿。

`test_llm_node_timeouts.py` 里那 5 条（`test_report_counts_degraded_cases_in_third_bucket`、
`test_pass_caret_excludes_case_with_any_degraded_round`、
`test_all_degraded_case_not_in_pass_at_k_either`、
`test_untested_split_into_partial_and_full`、
`test_partial_not_counted_as_pass_in_caret`）只覆盖
**「降级/未测如何影响两个口径的分母」**这一个角，不是上面三条。

## What Changes

新建 `data-lx-agent/tests/test_capability_report.py`，**9 条**测试，
三条断言各自都有测试，**每条附反证**（逐个注入缺陷验证测试真的会红）。

### 一、断言 ①：两个口径都打印

- `test_both_pass_at_k_and_pass_caret_k_are_printed` —— 构造含 `known_fail`
  的记录喂 `_print_capability_report`，`capsys` 抓输出；断言
  `pass@3` 与 `pass^3` **两行都出现**、各带分子分母、`known_fail` 不进分母。
- `test_pass_caret_zero_is_still_printed` —— 边界：`pass^k = 0` 也必须打印，
  不得省略（契约原文「即使 `pass^k = 0` 也必须打印该行」）。
- **反证**：删掉 `print(f'[REPORT] pass^{runs} ...')` 那一行 → **6 条红**。

### 二、断言 ②：`pass^k ≤ pass@k` 恒成立

- `test_pass_caret_k_never_exceeds_pass_at_k` —— `parametrize` 四组：
  单轮全过 / 2-of-3 通过 / 0 通过 / 含 partial 与 full。
  每组**同时断言不等式与四个数本身**。

  ⚠️ 只断不等式是不够的：把记录全构造成 0 通过，
  `0 ≤ 0` 恒成立，**永远绿**——那正是本变更禁止写的东西。
  所以每组都带期望元组 `(at_k, at_d, caret, caret_d)`，数值错了也红。

  ⚠️ 断言的是**分子**不是比率。2026-12-29 起两个口径的分母不再相同
  （`pass^k` 剔除未测），比率在两点分布下可以倒挂（A 全过 + B 多数投票挂
  = caret 1/1 100% vs at_k 1/2 50%）——那是分母不同的正常结果。
  「恒成立」只对分子成立：`caret_judged ⊆ judged`，且「每轮全过 ⇒ 多数投票通过」。

- **反证**：
  1. caret 分子从 `all(round_marks)` 改成多数投票 → `two_of_three` 组红
     （caret 1 → 2）；
  2. caret 不再剔除未测 → `partial_and_full` 组触发不等式断
     `pass^3=3 > pass@3=2`（证明不等式断言不是空转）。

### 三、断言 ③：subset 不报门禁结论

- `test_subset_run_skips_gate_and_reports_no_conclusion` —— `--only`：
  断言 `[GATE] SKIP (subset)` 出现，且**不得**出现 `[GATE] PASS` / `[GATE] FAIL`。
- `test_limit_also_skips_gate` —— `--limit` 走同一条路（只测 `--only`
  会漏掉「只给 `--limit`」时变红）。
- `test_full_run_does_report_gate_conclusion` —— **对照组**：
  不传 `--only`/`--limit` 时**必须**报门禁结论。
  没有这条，「subset 不报门禁」可以被「永远不报门禁」满足——
  那等于把门禁删了也全绿。
- **反证**：去掉 `main()` 里 `if args.only or args.limit: ... sys.exit(0)`
  这个分支、继续走 `_evaluate_gate` → 2 条红（exit 2 而非 0）。

### 四、把 mapping 改成 MAPPED

`openspec/spec_verifiers.yaml` 的 `eval-contract#能力报告`：

- `check: no_machine_check` → `check: pytest_collects`
- 加 `path: data-lx-agent/tests/test_capability_report.py`
- 加 **6 个 `node_ids`**（逐条点名，不是只给 path）

### 五、划掉 `roadmap/11:212` 待升级项

标 ✅ 已修复 + 变更名 + 三处数字（三态 48/25/5 → 49/24/5，单测 387 → 396）。

## 为什么不用代码内的断言而用「删一行 print」的反证

① 的字面是「两行都出现」——它天然是**输出面**的断言，只能在
`capsys` 上断。在内部变量上断（例如断 `pass_caret_k is not None`）
会漏掉「算了但没打印」这一种，正是契约原文「不得省略」要防的。

所以 ① 的测试只断言 stdout，反证也只动 stdout（删那行 print）。
这样两者在**同一个观测面**上，反证才有意义。

## 反证过程（逐个注入，注入后恢复）

| # | 注入 | 结果 |
|---|---|---|
| ① | 删掉 `print(f'[REPORT] pass^{runs} ...')` 那行 | 6 failed（3 passed） |
| ②-a | caret 分子 `all(round_marks)` → `sum(round_marks) >= ceil(runs/2)` | 3 failed（含 `two_of_three`: `(2,3,2,3) != (2,3,1,3)`） |
| ②-b | caret 不再剔除未测（`caret_judged = list(guard)`） | 1 failed：`partial_and_full: pass^3=3 > pass@3=2` |
| ③ | 去掉 subset 分支，让 `--only` 也走 `_evaluate_gate` | 2 failed（`assert 2 == 0`，打印了 `[GATE] FAIL 安全红线（C07 缺失）`） |

每次注入后均从备份恢复，`git diff` 确认 `eval/run_eval.py` 无改动。

## 踩到的坑（写下来免得重犯）

**1. 测试里 `main()` 会真的把 JSON 落到 `eval/results/`。**

第一次跑测试时真的生成了 3 份 `20261230-09*.json`（假记录，会污染
「全量 19 次 / 全绿 8 次」那类统计）。修法：`monkeypatch.setattr(_re, "RESULTS_DIR", tmp_path)`。
已删除那 3 份并确认 `eval/results/` 里 20261230 开头为 0 份。

**2. 反证 ② 第一次注入是错的（注入本身报 NameError）。**

写 `sum(r['round_marks']) >= need`，而 `need = math.ceil(runs/2)` 定义在
`pass_caret_k` **之后**（原代码顺序）→ 注入后变成 `NameError`，
9 条全红——**红的不是断言，是语法**，反证无效。
改成 `math.ceil(runs / 2)` 后只有 `two_of_three` 一条红，干净。

**3. 「只断不等式」会写出永远绿的测试。**

若四组都是 0 通过，`0 ≤ 0` 恒真。所以每组必须带期望元组。

## 不改的东西

- **不改 `run_eval.py`**：这一轮只改测试 + 映射 + 文档。`git diff` 为空。
- **不改任何 assert 条件来「让测试过」**：三条断言完全按契约原文写。
- **不归档**：本变更留在在途状态。

## 留下的欠账（如实记，不夹带）

1. **基线正文「两者分母相同」已过期**（`spec.md` 的 `能力报告` Requirement
   与 `两个口径的定义` Scenario）。2026-12-29 起 `pass^k` 剔除未测、
   `pass@k` 只剔除 full，分母已分别是 40 与 38。
   **需一次 `MODIFIED` 改正文**——这不在本变更范围（本变更只补测试与映射）。
   仍记在 `roadmap/11` 的相关条目与 `spec_verifiers.yaml` 的 note 里。
2. **`node_ids` 只验「测试还在」，不验「它现在是绿的」**——
   `pytest_collects` 的固有性质，别当全绿证明。
