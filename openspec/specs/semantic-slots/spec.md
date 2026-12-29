# 语义槽解析 · 增量契约

> 版本 2026-12（原 delta 来自 archive/semantic-slots，2026-12-10 补并入基线）

> 落地 C5（path 前缀）与 C6（时间键）。2026-12-10 归档，节点 resolve_org / resolve_time。

## Purpose
语义槽解析 SHALL 在生成 SQL 之前，把问句里的组织名与相对时间词解析成确定值，
保证同一句话每次落到同一段辖域与同一段时间。

## Requirements

### Requirement: 组织范围解析
组织范围解析 SHALL 把问句中的大区/省区/城市名转为 dim_org 的 path 前缀。

问句含组织名（大区/省区/城市）时，生成 SQL 前必须解析为路径前缀。

**候选集只有一个来源**：`dim_org`（`SELECT ... WHERE level BETWEEN 2 AND 4`）。
门店（`dim_store`）不参与组织名匹配——它们不是「优先级更低」，
而是**根本不在候选集里**。`detect_org` 从不查询 `dim_store`。

#### Scenario: 大区
- **GIVEN** 问句含「华东」
- **WHEN** `resolve_org`
- **THEN** `path_prefix="/HQ/R01/"`，`level=2`

#### Scenario: 省区
- **GIVEN** 问句含「湖南」
- **WHEN** `resolve_org`
- **THEN** `path_prefix="/HQ/R03/R03-P07/"`，`level=3`

#### Scenario: 城市
- **GIVEN** 问句含「长沙」
- **WHEN** `resolve_org`
- **THEN** `path_prefix` 以 `"/R03-P07-长沙/"` 结尾，`level=4`

#### Scenario: 组织优先于门店
- **GIVEN** 问句含「长沙」——该名称既是 `dim_org` 的城市节点，
  也出现在若干 `dim_store.store_name` 中（如「长沙万达广场店」）
- **WHEN** `resolve_org`
- **THEN** 命中 `dim_org` 中 `level=4` 的「长沙」城市节点，
  `path_prefix` 以 `/R03-P07-长沙/` 结尾，且 `matched_by == "org"`
- **AND** 门店名**不参与**匹配——`detect_org` 的候选集只来自
  `SELECT ... FROM dim_org WHERE level BETWEEN 2 AND 4`，
  **从不查询** `dim_store`
- **AND** 因此「组织优先于门店」不是一个被比较的优先级，
  而是「门店根本不在候选里」的必然结果

> **关于本节标题（2026-12-29）**：标题「组织优先于门店」是旧措辞，
> 它暗示存在「组织 vs 门店」两个候选、按优先级选其一——**这个行为从来不存在**。
> 本变更原本要把标题改成「组织名匹配只在 dim_org 内进行」，但 `openspec 2.2.0`
> 的 `MODIFIED` 校验不允许改名（改名会被判为「删除旧 Scenario」：`validate` 报
> ERROR「omits scenario(s) the current spec still has」，`archive` 拒绝；
> `REMOVED` + `ADDED` 同名需求又被判为「present in both」）。
> 故**标题逐字保留，实质内容按真实行为重写**：上面三条 THEN/AND 已把
> 「门店不在候选集」写成可证伪的断言（`matched_by == "org"` + 「从不查询
> `dim_store`」），标题不再有约束力。工具层限制已登记 `roadmap/11` 待升级项。

#### Scenario: 未识别
- **GIVEN** 问句不含组织名
- **WHEN** `resolve_org`
- **THEN** 不写 `org_scope`，上下文与变更前一致

### Requirement: 相对时间解析
相对时间解析 SHALL 把上周/本月/今年等时间词解析为 ISO 周、月份与日期区间。

#### Scenario: 上周
- **GIVEN** `as_of=20261209`（周三）
- **WHEN** 问句含「上周」
- **THEN** `granularity=week`，`week_key="2026-W49"`，`start=20261130`，`end=20261206`

#### Scenario: 本月
- **GIVEN** `as_of=20261209`
- **WHEN** 问句含「本月」
- **THEN** `month_key="2026-12"`，`start=20261201`，`end=20261209`

#### Scenario: 年初至今
- **GIVEN** `as_of=20261209`
- **WHEN** 问句含「今年」或「年初至今」
- **THEN** `year_key=2026`，`start=20260101`，`end=20261209`

#### Scenario: 未识别
- **GIVEN** 问句不含时间词
- **WHEN** `resolve_time`
- **THEN** 不写 `time_range`，行为与变更前一致

### Requirement: 节点契约一致
节点契约一致 SHALL 保证 graph-manifest 声明的节点集合与 add_node 注册的节点一致。

#### Scenario: manifest 与实现一致
- **GIVEN** manifest 声明的节点集合（当前 18 个）
- **WHEN** 校验脚本
- **THEN** 与 add_node 名称集合一致（数量与名称都一致），否则退出码 1
