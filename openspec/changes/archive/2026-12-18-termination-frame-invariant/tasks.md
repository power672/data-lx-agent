# Tasks

- [x] 1.1 新建 delta `specs/sse-protocol/spec.md`，写「终止帧不变式 [L0]」+ 3 条 Scenario
- [x] 1.2 delta 用 `## ADDED Requirements`，requirement 标题带 `[L0]` 标记
- [x] 2.1 `scripts/check_contracts.py` 的 `L0_MAP` 追加第 11 项
- [x] 3.1 `openspec validate termination-frame-invariant` → valid
- [x] 3.2 `openspec validate --specs` → 9 passed
- [x] 3.3 探针③ → PASS（条数仍 10，因 delta 未合入基线；见 proposal 的说明）
- [x] 3.4 探针七条 → 全 PASS
- [x] 3.5 `pytest` → 179 passed（不退化）

## 验证器对应关系

| Scenario | 现有验证 |
|---|---|
| 慢步骤不被心跳杀死 | `tests/test_silent_termination.py::test_heartbeat_does_not_cancel_slow_step` |
| 超时必须有话说 | `tests/test_silent_termination.py::test_total_timeout_emits_error_frame` |
| 校验重试耗尽 | `tests/test_silent_termination.py::test_retry_exhausted_emits_error_frame` |

三条测试在一期（`fix-silent-termination`）已落地并通过，本变更不新增测试——
契约的意义是把**已存在的验证**登记为 L0 的验证器，而不是再造一遍。

## 待办（归档后）

- delta 合入 `openspec/specs/sse-protocol/spec.md` 后，探针③ 的条数才会从 10 变 11。
  在那之前它报 10 是**正确**的：`L0_MAP` 先登记、基线后合入，是变更在途的正常形态。
