# Tasks

## 1. 多轮运行

- [x] 1.1 `run_eval.py` 增加 `--runs N`（默认 1）
- [x] 1.2 用例判定改为「N 轮中 ≥ ceil(N/2) 轮通过」
      记录每条用例的每轮结果（供 flaky 判定）
      ⚠️ `--runs 1` 时 ceil(1/2)=1，等价于「1 轮必须全过」——
      没有聚合空间。日常跑单轮会比现在严，这是预期。
      要分辨 flaky 必须 `--runs ≥ 2`。
- [x] 1.3 报告里标出 flaky 的用例（通过的轮数与总轮数）

## 2. known_fail 补强（不新建 quarantine 文件）

- [x] 2.1 `eval/cases_chain.yaml` 的 C13 设 `known_fail: true`，
      并补 `known_fail_reason` 与 `known_fail_since`
- [x] 2.2 新建 `tests/test_known_fail_reason.py`：
      遍历 `eval/cases*.yaml`（cases.yaml / cases-hard.yaml / cases_chain.yaml），
      凡出现 `known_fail: true` 的用例，
      必须同时有非空的 `known_fail_reason` 与 `known_fail_since`，否则 FAIL
      说明：三个文件都扫——只扫 cases_chain.yaml 等于给另外两个留了后门
- [x] 2.3 确认报告行为不变：`known_fail N/M（只记录，不计入通过率）`仍在打印
- [x] 2.4 阳性对照：把 C13 的 reason 删掉 → 2.2 的测试必须 FAIL

## 3. 门禁

- [x] 3.1 移除 `passed < total - 1`，改为「非 known_fail 用例必须全过」
- [x] 3.2 C07 安全红线保持不变（失败即 exit 2）
- [x] 3.3 退出码语义确认：0 通过 / 1 质量回退 / 2 安全红线
- [x] 3.4 把 `run_eval.py` 的 `--file` 默认值从 `cases.yaml` 改为 `cases_chain.yaml`
      理由：`cases.yaml` 头部写着「⚠️ 已作废（2026-12-11）」，26 条旧口径用例；
      代码却仍以它为默认。移除 `-1` 后，裸跑会对已作废用例做 26/26 硬校验。
      同时更新 `--help` 的说明文字（不再写"默认 eval/cases.yaml"）
      验收：`python eval/run_eval.py --help` 显示默认是 cases_chain.yaml；
      不带 --file 裸跑时加载 18 条而非 26 条

## 4. 验收

- [x] 4.1 构造 flaky 用例验证「三轮 ≥2 → PASS」
- [x] 4.2 构造**一条临时新增、不在 known_fail** 的稳定失败用例
      验证「exit 1」；验证后删除该用例
      ⚠️ 不能用 C13——它在 known_fail 里，不进 total，测不出 exit 1
- [x] 4.3 C13 设 known_fail 后，准确率不含它，且报告仍有 known_fail 行
- [x] 4.4 全量评测记录（`--runs 1` 与 `--runs 3` 各一次）
- [x] 4.5 pytest / 探针七条 / 自检
- [x] 4.6 同步 AGENTS.md 的单测条数（若新增测试）
