# 基线自洽 · 增量契约

## ADDED Requirement: 评测门禁可执行

run_eval 必须按门禁返回退出码，使 CI 能据此阻断合并。

### Scenario: 全量通过

- Given 未传 --only 且未传 --limit，13 条全部通过
- Then exit 0，末行打印 [GATE] PASS 13/13

### Scenario: 质量回退

- Given 全量运行且通过数 < 12
- Then exit 1

### Scenario: 安全红线

- Given C07（写意图拒绝）未通过
- Then exit 2，且优先于 exit 1

### Scenario: 子集运行

- Given 传了 --only 或 --limit
- Then 门禁跳过，exit 0，末行打印 [GATE] SKIP (subset)

## ADDED Requirement: 单路召回异常隔离

### Scenario: 单路失败

- Given 取值召回抛异常（如 ES 不可用）
- Then 记 warning 日志、推送 stage「取值召回失败，已跳过」、返回空列表；
其余两路照常返回，整轮不失败

### Scenario: 三路同时失败

- Given 三路都抛异常
- Then 仍返回空结果集且不抛异常，由生成阶段处理空上下文

## ADDED Requirement: L0 条款必须登记验证器

### Scenario: 新增未登记的 L0

- Given 某份基线新增了 [L0] 小节，但未在映射表登记
- Then check_contracts 的探针③ 失败并 exit 1，列出未登记条款

### Scenario: 已登记

- Given 所有 [L0] 小节均已登记
- Then 探针③ 通过，打印登记条数

## MODIFIED Requirement: 检索契约 §2

「三路缺一不可」的 status 由「待实现」改为「已实现（2026-12-10）」，
因 recall 异常隔离落地，单路失败可观测且不中断。
