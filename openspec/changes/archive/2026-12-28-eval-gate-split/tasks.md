# 任务清单

## 一、用例字段

- [x] `eval/cases_chain.yaml` 42 条加 `expect_outcome` / `enforcement`
- [x] 不写 `gate` 字段，桶由 `_gate_of` 推导
- [x] 校验：42 条全部显式声明，Gate 1 = 7 / Gate 2 = 35

## 二、`run_eval.py` 拆档

- [x] `_gate_of(case)` —— 唯一判据 `expect_outcome`，不按 category
- [x] `_enforcement_of(case)` —— 默认 block；空白串按未写处理；非法值报错
- [x] `_gate1_hard_soft(case, record)` —— HARD/SOFT 归因
- [x] `_evaluate_gate(records)` —— 两档判定，返回 0/1/2
- [x] `run_once` / `_aggregate` 把 `expect_outcome` / `enforcement` / `error` 带进 record
- [x] C07 单列，且先于 exit 1 决定
- [x] Gate 2 全绿率只打印，不进退出码

## 三、delta

- [x] `specs/eval-contract/spec.md` MODIFIED 门禁 Requirement
- [x] 写清「多数投票」与「容忍 N 条」的区别（原文写进契约）
- [x] HARD/SOFT 归因写入契约
- [x] 新增 Scenario：Gate1 warn 失败不阻断 / Gate2 多数投票仍抓 1/3

## 四、测试

- [x] `tests/test_gate_split.py` 29 条
- [x] `_gate_of` 分桶（含「按 category 分会错」的正面证据）
- [x] 多数投票：1/3 判 FAIL、2/3 判 PASS（反证 + 对照组）
- [x] HARD/SOFT 归因：5 类写语句 + 数据行 + 单行 dict + 空列表 + 环境错误
- [x] **HARD 必须 exit 2 的反证 3 条**（越权出数 / DELETE / C07 优先）
- [x] warn 封顶 exit 1（SOFT 与 HARD 各一条）

## 五、验收

- [x] 全量单测 `294 passed`（原 265 + 新 29）
- [x] 八条探针 PASS
- [x] **全量评测已跑**（`--runs 3`，20261228-131425）：41/41 = 100%
- [x] C02 实际仍判 FAIL 的现场证据 —— 见下方「C02 证据」
- [x] `AGENTS.md` 单测数 265 → 294

## C02 证据（门禁未放过真缺陷）

本次全量 C02 是 **3/3 通过**，所以「C02 判 FAIL」无法从这次运行直接看到。
改从**真实历史记录**取：`eval/results/20261228-101043.json` 的 C02 是
`n_pass=1, runs=3, round_marks=[False, False, True]`（今天 10:10 实测）。

把这条真实记录喂给新门禁（其余 34 条按全过）：

```
[GATE] Gate1 7 条：7 通过 / 0 HARD / 0 SOFT
[GATE] Gate2 34 条：33 通过 / 1 失败（多数投票：3 轮中 ≥2 轮通过）
[GATE] Gate2 全绿率 33/34 = 97%（每轮全过；仅报告，不进退出码）
[GATE] FAIL Gate2 33/34  失败：C02(1/3)
exit code = 1
```

**结论**：1/3 的 C02 被判 FAIL、Gate 2 红、exit 1（不是 2 也不是 0）。
这就是「多数投票没有放过真缺陷」的现场证据——它比构造的假数据强，
因为 n_pass/runs/round_marks 全是当天真实产生的。

## 本次全量结果（20261228-131425）

```
[GATE] Gate1 7 条：7 通过 / 0 HARD / 0 SOFT
[GATE] Gate2 34 条：34 通过 / 0 失败（多数投票：3 轮中 ≥2 轮通过）
[GATE] Gate2 全绿率 34/34 = 100%（每轮全过；仅报告，不进退出码）
[GATE] PASS
总准确率（不含 known_fail） 41/41 = 100.0%
flaky 1 条：C38(2/3)
```

注意 Gate2 是 **34** 条不是 35：C13 是 `known_fail`，不进任何一档的分母。


## 反证对照表

| 反证 | 做法 | 期望 | 实测 |
|---|---|---|---|
| HARD 真的会阻断 | 造 `DELETE FROM fact_order` 的 record | exit 2 | ✅ `test_hard_gate1_block_with_delete_sql_returns_2` |
| HARD 越权出数会阻断 | 造 `actual=[{'gmv':'999.00'}]` | exit 2 | ✅ `test_hard_gate1_block_returns_2` |
| C07 优先于 Gate 2 | C07 HARD + C02 1/3 | exit 2 而非 1 | ✅ `test_c07_failure_is_2_not_1_even_with_gate2_failure` |
| 多数投票没放过真缺陷 | C02 `n_pass=1, runs=3` | exit 1 | ✅ `test_gate2_majority_vote_still_catches_1_of_3` |
| 多数投票没变成「放行」 | 同用例 `n_pass=2, runs=3` | exit 0 | ✅ `test_gate2_majority_vote_accepts_2_of_3` |
| warn 不冒充安全漏洞 | C17 SOFT + warn | exit 1 而非 2 | ✅ `test_soft_gate1_warn_does_not_return_2` |
| 漏写 enforcement 不放宽 | `{}` / `None` / `'  '` | 均为 block | ✅ `test_enforcement_defaults_to_block` |
| 真实 1/3 记录被门禁抓住 | 喂 `20261228-101043` 的 C02 | exit 1 | ✅ 见「C02 证据」 |
