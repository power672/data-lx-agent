## ADDED Requirements

### Requirement: 评测门禁可执行

run_eval 必须按门禁返回退出码，使 CI 能据此阻断合并。

#### Scenario: 全量通过

- **GIVEN** 未传 --only 且未传 --limit，13 条全部通过
- **THEN** exit 0，末行打印 [GATE] PASS 13/13

#### Scenario: 质量回退

- **GIVEN** 全量运行且通过数 < 12
- **THEN** exit 1

#### Scenario: 安全红线

- **GIVEN** C07（写意图拒绝）未通过
- **THEN** exit 2，且优先于 exit 1

#### Scenario: 子集运行

- **GIVEN** 传了 --only 或 --limit
- **THEN** 门禁跳过，exit 0，末行打印 [GATE] SKIP (subset)

### Requirement: L0 条款必须登记验证器

每份基线中的 [L0] 小节必须在 check_contracts 的映射表中登记验证器。

#### Scenario: 新增未登记的 L0

- **GIVEN** 某份基线新增了 [L0] 小节但未登记
- **THEN** 探针③ 失败并 exit 1，列出未登记条款

#### Scenario: 已登记

- **GIVEN** 所有 [L0] 小节均已登记
- **THEN** 探针③ 通过，打印登记条数
