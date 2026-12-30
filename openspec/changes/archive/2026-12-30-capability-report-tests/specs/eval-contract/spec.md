## MODIFIED Requirements

### Requirement: 能力报告

每份评测报告 SHALL 同时给出两个通过口径，**两者 MUST 都报，MUST NOT 只报其中一个**。

`pass@k` 度量**能力**（会不会做），`pass^k` 度量**可靠性**（稳不稳定）。
两者的**分母不同**：`pass@k` 的分母 = 非 `known_fail` 用例数 − full 未测；
`pass^k` 的分母 = 非 `known_fail` 用例数 − partial − full。
「pass^k ≤ pass@k」只在**分子**上恒成立；**比率不一定**（分母不同）。
定义见「两个口径的定义」Scenario。

**`pass^k` 的当前值 MUST 出现在每一份报告里，不论它是 0 或非 0。** 它现在不阻断任何东西，
但它必须可见——否则「契约不可达」这件事会再次从视野里消失。
把它藏起来就是 2026-12-24 到 12-29 之间发生的事。

本口径的数值 MUST NOT 作为门禁判据使用，见「门禁」Requirement。

#### Scenario: 两个口径的定义

- **GIVEN** N 轮评测的逐条 `round_marks`
- **THEN** `pass@k` = 多数投票判 PASS（N 轮中 ≥ `ceil(N/2)` 轮通过）的用例数
- **AND** `pass^k` = N 轮**每轮**都通过的用例数
- **AND** 分母不是 `len(cases)`（42 条里 1 条 `known_fail`）：
  `pass@k` 的分母 = 非 `known_fail` 用例数 − full 未测；
  `pass^k` 的分母 = 非 `known_fail` 用例数 − partial − full

#### Scenario: 两个口径都打印

- **WHEN** 运行全量评测（未传 `--only` 且未传 `--limit`）
- **THEN** 报告含 `pass@k` 与 `pass^k` 两行，且各带分子分母
- **AND** 即使 `pass^k = 0` 也必须打印该行，不得省略、不得折叠为「全部 flaky」

#### Scenario: pass^k 不大于 pass@k

- **WHEN** 报告同时给出两个口径
- **THEN** `pass^k` 的**分子** ≤ `pass@k` 的**分子**；若分子倒挂说明统计有误
- **AND** 比率可以倒挂（分母不同：41 与 38 时 pass^k 的比率可高于 pass@k）——
  所以该不等式只约束分子，不约束比率

#### Scenario: subset 运行不报口径

- **WHEN** 传了 `--only` 或 `--limit`
- **THEN** 不打印门禁结论，两个口径的数仍可打印但其标签须标明是子集
  （子集的两个数不能与全量历史上的数比较）
