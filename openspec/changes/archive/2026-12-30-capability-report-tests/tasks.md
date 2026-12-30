# 任务清单

## 一、新建测试文件（`tests/test_capability_report.py`）

- [x] 按路径加载 `eval/run_eval.py`（不 import `app.*`，与 `test_gate_split.py` 同一手法）
- [x] `_mk(cid, marks, degs, passed, known_fail)` 按 `_aggregate` 输出形状造记录
- [x] `_out(capsys, records, runs)` 喂 `_print_capability_report` 抓 stdout
- [x] `_nums(out, runs)` 从报告抠 `pass@k = a/b` 与 `pass^k = c/d` 四个数

## 二、断言 ① 两个口径都打印

- [x] `test_both_pass_at_k_and_pass_caret_k_are_printed`（含 known_fail 不进分母）
- [x] `test_pass_caret_zero_is_still_printed`（`pass^k=0` 也必须打印）

## 三、断言 ② `pass^k ≤ pass@k`

- [x] `test_pass_caret_k_never_exceeds_pass_at_k`（parametrize 4 组）
- [x] 每组同时断言**不等式**与**四个数本身**（只断不等式会被全 0 满足）
- [x] 断言的是**分子**（分母已不同，比率可倒挂，见 docstring）

## 四、断言 ③ subset 不报门禁

- [x] `test_subset_run_skips_gate_and_reports_no_conclusion`（`--only`）
- [x] `test_limit_also_skips_gate`（`--limit`）
- [x] `test_full_run_does_report_gate_conclusion`（**对照组**：全量必须报门禁）
- [x] `_run_main` 里 `monkeypatch.setattr(_re, "RESULTS_DIR", tmp_path)`
      （⚠️ 不拦 AI 会往 `eval/results/` 落 3 份假 JSON，第一次跑时真的发生了）

## 五、三条反证（逐个注入 + 恢复）

- [x] 反证 ①：删 `print(pass^)` 那行 → 6 failed
- [x] 反证 ②-a：caret 分子改多数投票 → 3 failed（`two_of_three` 1→2）
- [x] 反证 ②-b：caret 不剔除未测 → 1 failed（`pass^3=3 > pass@3=2`）
- [x] 反证 ③：去掉 subset 分支 → 2 failed（`assert 2 == 0`）
- [x] 全部恢复，`git diff eval/run_eval.py` 为空
- [x] `eval/results/` 20261230 开头的文件数 = 0（测试不污染结果目录）

## 六、mapping 改 MAPPED

- [x] `eval-contract#能力报告`：`no_machine_check` → `pytest_collects`
- [x] 加 `path: data-lx-agent/tests/test_capability_report.py`
- [x] 加 6 个 `node_ids`（逐条点名）
- [x] note 写清三条各是哪些测试 + 反证 + 两处坑 + 遗留的正文欠账
- [x] `node_ids` 缺陷注入验证：改名一条 → `BROKEN 1 条`（该文件收集到 9 项）

## 七、文档同步

- [x] `roadmap/11:212` 标 ✅ 已修复 + 变更名（首列加删除线）
- [x] `roadmap/11:135` 三态副本（49/24/5/78 + 49 条有机械判据 + 24 条无）
- [x] `roadmap/11:137-144` 引用块副本（49/24/5）
- [x] `roadmap/11:363` 最近归档里「零测试守护」改成「当时零测试，12-30 已补」
- [x] `AGENTS.md` 守卫单测条数 387 → 396（探针 [6/8] 报的实数）
- [x] `TEMP-work-plan.md`：67 条有效（73/6/67）、阶段三 54 条、E5 段补 12-30 记录

## 八、验收

- [x] 新测试全绿：`9 passed`
- [x] 全量单测 387 → **396 passed**
- [x] `check_evidence --specs`：**49 / 24 / 5 / 78**，BROKEN 0，PASS
- [x] 八条探针 PASS（[6/8] 按报的实改 AGENTS.md 后转绿）
- [x] 三态副本 3 处全部一致
