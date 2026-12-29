## ADDED Requirements

### Requirement: 关键路径超时与降级

调用 LLM 的节点 MUST 有**单步超时**，且超时 MUST NOT 表现为「整轮无结果」。

LLM 客户端 MUST 设置 `request_timeout`，取值 MUST 大于「已观测到的最慢正常调用」
（否则误杀）且小于进程级总预算 `_TOTAL_TIMEOUT`（否则护栏永不触发）。
当前取值 **90 秒**：历史最慢正常调用为 71 秒（`generate_sql`），总预算 180 秒。

LLM 客户端 MUST **显式**设置 `max_retries=0`。理由：该参数默认 `None`，而底层
SDK 在 `None` 时重试 2 次（共 3 次尝试），使实际超时变成 `3 × request_timeout`
——90 秒会退化为约 270 秒，反而超过 180 秒总预算，护栏失效。
「不传」不等于「不重试」，故 MUST NOT 依赖默认值表达该意图。

`filter_table` MUST 有 60 秒单步超时，超时后 MUST **降级为「不剪表」**
（保留全部候选表继续执行），MUST NOT 让该轮直接失败——它只做「收敛」，
不剪的代价是 prompt 略大，失败的代价是整轮无结果。

降级 MUST 同时可观测（缺任一项即等同于「静默用全表」，禁止）：
推一个包含「表筛选超时，已保留全部候选表」的 `stage` 帧；审计 `outcome`
保持不变但附 `degraded` 标记；评测把该轮计为 `DEGRADED` 而非 PASS / FAIL。

评测摘要 MUST 打印各轮环境故障数与降级轮次数，并在「某轮 ENV 数 > 上一轮 3 倍」
或「某轮通过率比其余轮低 20pp 以上」时打印 `⚠️ [REPORT] 本轮结果可能不可信`。
该提示**只报告，不阻断**（同 `pass^k`：必须可见，但不改判据）。

#### Scenario: 单步超时触发降级而非失败

- **WHEN** `filter_table` 的 LLM 调用超过 60 秒仍未返回
- **THEN** 该节点放弃过滤、保留全部候选表继续执行
- **AND** 推一个 `stage` 帧说明「表筛选超时，已保留全部候选表」
- **AND** 该轮仍能产出结果，MUST NOT 因此变成整轮无结果

#### Scenario: 降级不伪装成失败也不伪装成通过

- **WHEN** 某条用例的某一轮发生 `filter_table` 降级
- **THEN** 该轮在评测里计为 `DEGRADED`，MUST NOT 计为 PASS，MUST NOT 计为 FAIL
- **AND** 审计的 `outcome` 保持原值，另附 `degraded` 标记
- **AND** 该轮 MUST 退出判定分母（不是「打了标记但仍按 old 判据计入」）；
  该条若所有轮都降级，判定为「未测」的 `full` 类，处理见下一 Scenario

#### Scenario: 两个能力口径对降级的处理不同（各写明）

**「未测」是一个独立的结果状态，不是「剔除」。**
一条用例若含降级轮，SHALL 按降级轮的数量分为两类：

| 状态 | 定义 | `pass@k` | `pass^k` |
|---|---|---|---|
| `partial`（部分未测） | 至少一轮降级、至少一轮有效 | **计入**（降级轮算一次尝试） | **剔除**（该条不是「每轮都验证过」） |
| `full`（全部未测） | 全轮降级，无任何有效结果 | **剔除** | **剔除** |

`pass^k` 的分子与分母 SHALL 都排除 `partial` 与 `full`；
`pass@k` 只排除 `full`。
报告中 SHALL 单独列出「未测」条数，并标注是 `partial` 还是 `full`；
两类都为空时 SHALL 仍打印「未测 = 0 条」——「没有未测」是一个需要被看见的结论。

**MUST NOT** 把 `partial` 计为「通过」——那是把「未验证」当成「已验证」。
**MUST NOT** 把 `full` 计为「失败」——那是把「没测成」当成「测出错了」。

- **WHEN** 某条用例有任意一轮发生降级（不要求全轮）
- **THEN** 该条 MUST 从 `pass^k` 的**分子与分母**中剔除，并单独计数为「未测」。
  **MUST NOT** 把降级轮计为「通过」——那是把「未验证」当成「已验证」。
- **AND** 该条 MUST 仍留在 `pass@k` 的分子与分母中：降级后仍给出了结果，
  当作一次「尝试」是合理的；`pass@k` 检验的是「答得对不对」，
  不是「有没有走最优路径」。
- **AND** 报告 MUST 同时打印两者各自的分母，并显式说明「已剔除 N 条未测」，
  否则分母不一致会被读成算错。
- **AND** 「未测」MUST 按 `partial` / `full` 分类列出；`full` 类 MUST NOT
  计入 `pass@k`（它连一次有效尝试都没有）。

#### Scenario: 标记必须落在主标记位

- **WHEN** 某轮的汇总行被打印
- **THEN** 降级轮的主标记 MUST 是 `DEGRADED`
- **AND** MUST NOT 输出成 `[PASS] ... [DEGRADED:xxx]` 这种「主标记通过、
  另挂一个后缀」的形式——那只让人看见 PASS，看不见降级

#### Scenario: HTTP 层先于进程预算超时

- **WHEN** 某次 LLM 调用永不返回
- **THEN** 90 秒时由 `request_timeout` 抛超时，MUST NOT 等到 180 秒进程兜底
- **AND** 抛出的超时 MUST NOT 被自动重试掩盖

#### Scenario: 不静默使用全表

- **WHEN** `filter_table` 因超时降级
- **THEN** `stage` 帧、审计 `degraded` 标记、评测 `DEGRADED` 计数三者都必须产生
- **AND** 三者缺任一项即视为「静默用全表」，属实现缺陷

#### Scenario: 单轮掉队可被发现

- **WHEN** 某轮通过率比其余轮低 20pp 以上（例如两轮 100%、一轮 60%）
- **THEN** 打印 `⚠️ [REPORT] 本轮结果可能不可信`
- **AND** 退出码不受该提示影响

## MODIFIED Requirements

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
某轮 ENV 数 > 上一轮 ENV 数的 3 倍；各轮通过率标准差 > 20pp；
**或某轮通过率比其余轮低 20pp 以上**（2026-12-29 新增：后两条对
「两轮 100%、一轮 60%」这种单轮掉队不够敏感——标准差只有 18.9pp，不触发）。
该提示**只报告，不阻断**（同「门禁」Requirement：能力与拦截至此分开）。

「环境故障」（`ENV`）的口径 MUST 按**证据**判定，不得按「现象看起来像慢」判定：
SQL 从未生成（审计 `sql_hash=null`）、或失败发生在 SQL 执行之前的
LLM 节点上、且该用例历史上从未超时 → 记 `ENV`（端点抖动），MUST NOT 记 `PERF`。
只有「SQL 真的执行了且真的很慢」才属 `PERF`（产品性能缺陷，不可剔除）。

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
- **WHEN** 某轮 ENV 数超过上一轮 ENV 数的 3 倍，或各轮通过率标准差 > 20pp，
  或某轮通过率比其余轮低 20pp 以上
- **THEN** 打印 `⚠️ [REPORT] 本轮结果可能不可信`
- **AND** 退出码不受该提示影响

#### Scenario: 三轮通过率同量级
- **WHEN** 全量跑 `--runs 3`
- **THEN** 各轮 ENV 数不随轮次单调递增，通过率不出现「首轮最高、末轮近零」的崩塌形态
- **AND** 该形态若出现，按「不可信」处理，不得当作模型退化记入结论

#### Scenario: 超时不得记作产品性能
- **WHEN** 某条用例因 `outcome=timeout` 失败，但审计 `sql_hash=null`
  （SQL 从未生成）或失败发生在 `generate_sql` 之前的节点
- **THEN** 记为 `ENV`（端点抖动），MUST NOT 记为 `PERF`
- **AND** MUST NOT 以「产品性能缺陷」为由把它从统计里剔除或标注为不可修
