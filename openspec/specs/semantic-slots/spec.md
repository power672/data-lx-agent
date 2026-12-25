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

#### Scenario: 大区
- **GIVEN** 含"华东" / **WHEN** resolve_org / **THEN** path_prefix="/HQ/R01/"，level=2

#### Scenario: 省区
- **GIVEN** 含"湖南" / **WHEN** resolve_org / **THEN** path_prefix="/HQ/R03/R03-P07/"，level=3

#### Scenario: 城市
- **GIVEN** 含"长沙" / **WHEN** resolve_org / **THEN** path_prefix 以 "/R03-P07-长沙/" 结尾，level=4

#### Scenario: 组织优先于门店
- **GIVEN** "长沙"既是城市节点也出现在门店名中 / **WHEN** resolve_org / **THEN** 取 level=4 城市节点，并记日志

#### Scenario: 未识别
- **GIVEN** 不含组织名 / **WHEN** resolve_org / **THEN** 不写 org_scope，上下文与变更前一致

### Requirement: 相对时间解析
相对时间解析 SHALL 把上周/本月/今年等时间词解析为 ISO 周、月份与日期区间。

#### Scenario: 上周
- **GIVEN** as_of=20261209 / **WHEN** 含"上周" / **THEN** week, "2026-W49", 20261130, 20261206

#### Scenario: 本月
- **GIVEN** as_of=20261209 / **WHEN** 含"本月" / **THEN** "2026-12", 20261201, 20261209

#### Scenario: 年初至今
- **GIVEN** as_of=20261209 / **WHEN** 含"今年"或"年初至今" / **THEN** 2026, 20260101, 20261209

#### Scenario: 未识别
- **GIVEN** 不含时间词 / **WHEN** resolve_time / **THEN** 不写 time_range，行为与变更前一致

### Requirement: 节点契约一致
节点契约一致 SHALL 保证 graph-manifest 声明的节点集合与 add_node 注册的节点一致。

#### Scenario: manifest 与实现一致
- **GIVEN** manifest 声明的节点集合（当前 18 个）
- **WHEN** 校验脚本
- **THEN** 与 add_node 名称集合一致（数量与名称都一致），否则退出码 1
