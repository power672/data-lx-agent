## ADDED Requirements

### Requirement: 单路召回异常隔离

三条召回路径中任一路失败，不得中断整轮查询。

#### Scenario: 单路失败

- **GIVEN** 取值召回抛异常（如 ES 不可用）
- **THEN** 记 warning 日志、推送 stage「取值召回失败，已跳过」、返回空列表；
其余两路照常返回，整轮不失败

#### Scenario: 三路同时失败

- **GIVEN** 三路都抛异常
- **THEN** 仍返回空结果集且不抛异常，由生成阶段处理空上下文
