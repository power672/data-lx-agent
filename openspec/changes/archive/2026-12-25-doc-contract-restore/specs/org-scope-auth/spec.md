## MODIFIED Requirements

### Requirement: 列级：投影裁剪 [L1]

列级裁剪 SHALL 按「属性求交」判定可见性，并推送 `scope_notice`。

- 身份携带**允许的敏感级别集合**（JWT claim `cols`），列携带敏感级别（**应由元数据 `meta.column_info.sensitivity` 承载**）
- **当前实现状态：未达成**——敏感级别仍由代码常量 `app/agent/scope_columns.py` 的 `COLUMN_SENSITIVITY` 承载。加一个敏感列需改代码并重新发布，做不到「配置驱动」。这是 `roadmap/11` 的「敏感列清单仍是代码常量」行，属三步曲 P2 的欠账
- 判据：`列敏感级别 ∈ 身份允许集合`；不在集合内即裁
- 未登记的列一律视为 `public`；身份集合为空 → 除 public 外全部不可见
- 敏感列与级别的对应关系是**列的事实**，不得由角色推导
- 判据按 SQL 血缘（投影引用了哪些源列）而非结果列名，别名与聚合函数不改变判定
- 不可用"返回 NULL"代替裁剪（会误导）
- 级别的承载位置随演进迁移；新增敏感列须走变更，不得另立第二份

#### Scenario: 敏感列被裁

- **WHEN** 结果集投影中引用了敏感级别不在身份允许集合内的列
- **THEN** 该列被裁掉，且先推 `scope_notice` 帧再推 `result` 帧

#### Scenario: 有权角色不裁

- **WHEN** 身份允许集合包含该列的敏感级别（如含 `cost`）且结果引用该列
- **THEN** 列完整返回，不推 `scope_notice`

#### Scenario: 未知角色默认拒绝

- **WHEN** 身份允许集合为空，或列引用了未授予任何级别的敏感列
- **THEN** 视为不可见并裁掉（结构性默认拒绝），不因"角色未登记"而放行

#### Scenario: 级别的唯一来源

- **WHEN** 需要判定某列的敏感级别
- **THEN** 唯一来源是元数据 `meta.column_info.sensitivity`
- **AND** **当前未达成**：该列尚不存在，级别暂由 `app/agent/scope_columns.py` 的 `COLUMN_SENSITIVITY` 常量承担；常量是实现现状，不是契约指定的来源
- **AND** 迁移期间不得另立第二份级别表——常量与元数据只能有一处是权威，且必须在 `roadmap/11` 写明当前是哪一处

#### Scenario: 加敏感列不需改代码（当前未达成）

- **GIVEN** 运维要新增一个敏感列
- **WHEN** 在 `meta.column_info` 中标 `sensitivity`
- **THEN** 系统即按新级别裁剪，不需要改代码、不需要发版
- **AND** **当前未达成**：须改 `COLUMN_SENSITIVITY` 常量并重新部署（P2 迁移后本条转为已达成）
