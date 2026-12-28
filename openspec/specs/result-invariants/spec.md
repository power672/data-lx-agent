# result-invariants Specification

## Purpose

在「SQL 合法但答案错」这一类缺陷上补一层**结果层**检查：
`validate_sql` 的七项守卫服务于「会不会伤到数据或放大行数」，
而 C02 那种占比恒 100% 的错误完全合法——EXPLAIN 通过、行数不放大、
AST 无危险节点，**只是答案错**，SQL 层一项都拦不住。

本能力只做**结构签名**级的标记：不需要知道指标口径、不加类型系统，
命中即作为附带信息写进 `DataAgentState.result_warnings` 并透传到审计与评测，
**不改 result 帧、不阻断、不进退出码**——因为命中的可能是合法答案
（如单维度只有 1 个分组时占比 100%）。先让它可见，再谈阻断。

## Requirements

### Requirement: 结果层不变量只标记不阻断

系统 SHALL 在 `execute_sql` 拿到查询结果后、推送 `result` 帧之前，执行两条
结构不变量检查，并把命中项作为**附带信息**写入 `DataAgentState.result_warnings`。

两条不变量 SHALL 为：

| 编号 | 触发签名 | 含义 |
|---|---|---|
| I1 | 恰 1 行 + 含分母语义的窗口函数 + 含 `GROUP BY` + 某数值列 == 100.00（容差 0.01） | 分组被外层 `WHERE` 截成单行，窗口函数分母 = 自身 |
| I3 | 结果含 0 且 SQL 含 `COALESCE(SUM(` 或 `IFNULL(SUM(` | 把「无数据」兜成「0」 |

两条 MUST 全部满足以下纪律：

1. **不改 `result` 帧内容**。命中的可能是「单维度只有 1 个分组时占比 100%」
   这种**合法答案**，数据必须原样返回。
2. **不阻断、不抛异常**。任一检查内部异常 SHALL 被吞掉并记 warning，
   不得向上传播——结果层检查若自己变成新的失败源，比不检查更糟。
3. **文案写「疑似」，不写「错误」**。两条都有已知误报场景，措辞不得断言结论。
4. **全 NULL 不作为异常信号**（原 I2 已删除，见下条 Scenario）。

**为什么不做成 SQL 层校验**：C02 的失败 SQL 完全合法——
EXPLAIN 通过、行数不放大、AST 无危险节点。`validate_sql` 的七项检查服务于
「会不会伤到数据」，而这里要抓的是「答案对不对」，两者视角不同，不能合并。

#### Scenario: 真实 C02 形态被标记
- **WHEN** SQL 为「内层 `GROUP BY` + 外层 `WHERE` 过滤到单一分组 + 外层 `SUM(...) OVER ()`」，结果 1 行且占比 `100.000000`
- **THEN** I1 命中，`result_warnings` 含 `code == "suspect_self_denominator"`，且 `result` 帧内容不变

#### Scenario: 合法单分组占比 100% 不被当成错误
- **WHEN** 单维度确实只有 1 个分组，占比 100% 是正确答案
- **THEN** I1 同样命中（结构签名相同，分不开），但仅标记，不阻断、不判错

#### Scenario: 检查自身异常不影响查询
- **WHEN** 两条检查中任一条抛出异常
- **THEN** 该异常被吞掉，`check_result_invariants` 返回其余命中项（或空列表），查询正常返回

#### Scenario: 全 NULL 不作为异常信号
- **GIVEN** 某条只在裸聚合上取值的查询匹配 0 行
- **WHEN** 数据库返回 1 行 NULL
- **THEN** 这属于 SQL 标准语义，**不产生 result_warning**
- **AND** 「真选错列导致全 NULL」的检测需要指标类型信息，不在本契约范围
  （见 `roadmap/11` 的语义层相关项）

### Requirement: 结果层命中的透传不改 outcome

结果层命中 SHALL 透传到审计与评测，且 **MUST NOT 改变任何 outcome 判定**。

- 审计记录 SHALL 含 `result_warnings` 字段；未命中时写 `null` 而非省略该键。
  `outcome` MUST 保持 `ok` / `rejected` / `claim` / `timeout` / `disconnected` 等原取值，
  **不得新增 `suspicious`**。
- 评测 record SHALL 含 `result_warnings`，终端 SHALL 打印 `[WARN] <id> <message>`；
  该字段 **MUST NOT 进入退出码判定**。

**为什么两层都不改 outcome**：两条不变量的误报率注定不为零
（合法单分组 100%、真·零销售都会命中）。把误报做成失败或异常状态，
会让合法查询在审计与门禁里显形为问题，最终使这套标记失去可信度。
取向与 eval-contract 的 HARD/SOFT 归因一致：**先让它可见，再谈阻断**。

#### Scenario: 命中不改变审计 outcome
- **WHEN** 某一轮查询命中 `suspect_self_denominator` 且查询本身成功
- **THEN** 审计 `outcome` 仍为 `ok`，`result_warnings` 携带命中清单

#### Scenario: 命中不改变门禁退出码
- **WHEN** 全量评测中有用例命中 `result_warnings`，但判定为 PASS
- **THEN** 门禁退出码不变，仅终端多出一行 `[WARN]`
