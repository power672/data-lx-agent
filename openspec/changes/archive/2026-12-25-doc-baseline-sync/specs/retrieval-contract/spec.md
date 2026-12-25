## MODIFIED Requirements

### Requirement: 变更规则 [L0]
参数变更 SHALL 先跑三轮护栏并留下记录，再单独提交。

调整任一参数（score_threshold / threshold / limit）必须：

1. 跑全量护栏 `--runs 3`，**非 `known_fail` 用例每轮全过**；任一轮失败即阻断；结果记入本表
2. 在本表记录改动日期与原因
3. 单独提交，不与其他改动混合

#### Scenario: 参数变更流程
- **WHEN** 调整 score_threshold / threshold / limit 中任一项
- **THEN** 三轮均无非 `known_fail` 用例失败、记录日期与原因、单独提交

#### Scenario: 单轮掉一条即阻断
- **GIVEN** 全量护栏中有 1 条非 `known_fail` 用例在某一轮失败
- **WHEN** 判定本轮是否通过
- **THEN** 该轮不通过，参数变更被阻断
- **AND** 不存在「允许掉 1 条」的容差（该容差已于 2026-12-16 从 `eval-contract` 删除，原文注明「该规则不得恢复」）
