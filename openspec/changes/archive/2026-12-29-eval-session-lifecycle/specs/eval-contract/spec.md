## ADDED Requirements

### Requirement: 工具可信性

评测工具的**自身故障** SHALL 与被测对象的失败分开记账，且工具故障 MUST NOT 伪装成低通过率。

`run_eval.py` 的数据库 session 生命周期 MUST 以**单条用例**为界（含该条的 N 轮），
并在交还连接前显式 `rollback()`。MUST NOT 用一个 session 覆盖整次评测的多轮多条用例。

理由：2026-12-29 实测，一次 `Lost connection` 让坏死的 session 连锁拖垮剩余 27 条 × 1~2 轮，
第三轮通过率从 78.0% 掉到 2.4%，而报告本身**不报错**——`pass@3 = 19/41 = 46.3%`
看起来只是一个偏低但合理的数。工具故障一旦能伪装成模型退化，整条 E 系列的结论都会被它污染。

`dw_mysql_repository` 的查询入口 MUST 在 `PendingRollbackError` / `DBAPIError` 时
尽力 `rollback()` 后**照原样上抛**。两条禁令：rollback 自身失败时记 WARNING 后
按原路径上抛原始异常（MUST NOT 用 rollback 异常覆盖它）；MUST NOT 在此静默重试
——重试会把「连接断了」改写成「查询结果异常」。

评测摘要 MUST 在下列任一情形打印 `⚠️ [REPORT] 本轮结果可能不可信`：
某轮 ENV 数 > 上一轮 ENV 数的 3 倍；或各轮通过率标准差 > 20pp。
该提示**只报告，不阻断**（同「门禁」Requirement：能力与拦截至此分开）。

#### Scenario: 单条断连不拖垮后续
- **WHEN** 某条用例的查询抛 `Lost connection`（或 `PendingRollbackError`）
- **THEN** 该条记为 ENV 失败
- **AND** 下一条用例仍能正常查询并给出结果，不得连锁失败

#### Scenario: session 以单条用例为界
- **WHEN** 评测按 `--runs N` 跑多条用例
- **THEN** 每条用例使用独立的 session，且退出前调用 `rollback()`
- **AND** 同一轮内不同用例不共享 session

#### Scenario: rollback 失败不吞掉原始异常
- **WHEN** 兜底 `rollback()` 自身也抛异常（连接已真断）
- **THEN** 记一条 WARNING
- **AND** 原始异常按原路径上抛，不得被 rollback 的异常替换

#### Scenario: 不静默重试
- **WHEN** 查询遇到连接类异常
- **THEN** 直接上抛，MUST NOT 自动重试后把结果当成功

#### Scenario: 某轮结果异常可见
- **WHEN** 某轮 ENV 数超过上一轮 ENV 数的 3 倍，或各轮通过率标准差 > 20pp
- **THEN** 打印 `⚠️ [REPORT] 本轮结果可能不可信`
- **AND** 退出码不受该提示影响

#### Scenario: 三轮通过率同量级
- **WHEN** 全量跑 `--runs 3`
- **THEN** 各轮 ENV 数不随轮次单调递增，通过率不出现「首轮最高、末轮近零」的崩塌形态
- **AND** 该形态若出现，按「不可信」处理，不得当作模型退化记入结论
