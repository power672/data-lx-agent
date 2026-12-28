## ADDED Requirements

### Requirement: 结构化口径进入检索 payload

`meta.metric_info.formula` SHALL 被写入 Qdrant 指标集合的 payload，键名 `formula`。

- 有非空白值时写入，值为 `formula` 原文（不做改写、不补 JOIN）。
- `formula` 为 `NULL`、空串或纯空白时，payload **MUST NOT** 含 `formula` 键
  （不得写入 `None`）：「旧 payload 无此键」与「此指标无口径」必须是同一状态。
- payload 原有的 5 个键（`id` / `name` / `description` / `relevant_columns` / `alias`）
  MUST 保持不变。

#### Scenario: 有口径的指标
- **GIVEN** 某指标 `formula` 为 `SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)`
- **WHEN** 重建知识库
- **THEN** 该指标在 Qdrant 的 payload 含 `formula` 键，值与 `metric_info` 表一致

#### Scenario: 无口径的指标
- **GIVEN** 某指标 `formula` 为 `NULL` 或空串
- **WHEN** 重建知识库
- **THEN** 该指标 payload **不含** `formula` 键，且不写入 `None`

### Requirement: 口径的向后兼容透传

`MetricInfoState.formula` SHALL 为 `NotRequired[str]`；读取 payload 时
MUST 使用 `.get()`，键缺失时不得抛 `KeyError`。

理由：`formula` 是后加的键，重建知识库之前写入的 payload 没有它，
而读路径位于每次问数的链路上——一次漏重建不得使接口不可用。

`formula` 为 `None` 或空白时，转换结果 MUST NOT 写这个键
（不写字面 `None`），与 payload 侧保持同一状态语义。

#### Scenario: 重建前的旧 payload
- **GIVEN** 某指标 payload 只有 5 个旧键、无 `formula`
- **WHEN** `convert_metric_info_from_qdrant_to_state` 处理它
- **THEN** 返回的 state 不含 `formula` 键，无异常

#### Scenario: 有口径时原样透传
- **GIVEN** payload 含 `formula` 且非空白
- **WHEN** 转换进图状态
- **THEN** state 的 `formula` 与 payload 值逐字相同

### Requirement: prompt 中的口径呈现

`generate_sql` 的指标段 SHALL 按「一条指标一组」渲染，组内含
`- <name>` / `说明：<description>` / `口径：<formula>` 三类行；
`口径：` 行 MUST 只在 `formula` 非空白时出现。

「天数分母」警告 SHALL 只在 `formula` 同时含 `COUNT(DISTINCT`（不区分大小写）
与 `date`（不区分大小写）时追加，MUST NOT 对不满足此条件的指标追加。

理由：24 个指标里只有 2 条按天数算分母。若对所有指标都挂警告，
模型会将其视为模板噪音并忽略，警告失去作用。

#### Scenario: 天数分母的指标挂警告
- **GIVEN** `sales_per_sqm` 的 formula 为 `SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)/(SELECT SUM(area_sqm) FROM dw.dim_store)`
- **WHEN** 渲染指标段
- **THEN** 该指标下出现「⚠️ 分母的「天数」必须用 COUNT(DISTINCT date_id)」一行

#### Scenario: 非天数分母的指标不挂警告
- **GIVEN** `AOV` 的 formula 为 `SUM(fact_order.order_amount)/COUNT(DISTINCT fact_order.order_id)`
- **WHEN** 渲染指标段
- **THEN** 该指标只有「口径：」一行，无警告行

#### Scenario: 无口径的指标
- **GIVEN** 某指标 state 中无 `formula` 键
- **WHEN** 渲染指标段
- **THEN** 该指标只有名称与说明两行，不出现「口径：」，也不出现字面 `None`

### Requirement: 不在提示词与代码中新增口径知识

本能力 SHALL 只渲染 `metric_info` 表里的口径，MUST NOT 在 prompt 模板
或代码中写入任何公式字面量。

（对应 `metric-governance#唯一来源 [L0]`：口径只有一个来源，改口径只改一处。）

#### Scenario: 改口径只改配置
- **GIVEN** 需要调整 `AOV` 的分母
- **WHEN** 只改 `meta_config_chain.yaml` 并重建知识库
- **THEN** prompt 里出现的就是新口径，无需改 prompt 模板或代码
