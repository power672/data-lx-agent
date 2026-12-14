## MODIFIED Requirements

### Requirement: 列级：投影裁剪 [L1]
列级裁剪 SHALL 按「属性求交」判定可见性，并推送 `scope_notice`。

- 身份携带**允许的敏感级别集合**（JWT claim `cols`），列携带敏感级别（当前由元数据配置承载）
- 判据：`列敏感级别 ∈ 身份允许集合`；不在集合内即裁
- 未登记的列一律视为 `public`；身份集合为空 → 除 public 外全部不可见
- 敏感列与级别的对应关系是**列的事实**，不得由角色推导
- 判据按 SQL 血缘（投影引用了哪些源列）而非结果列名，别名与聚合函数不改变判定
- 不可用"返回 NULL"代替裁剪（会误导）
- 级别的承载位置随演进迁移；新增敏感列须走变更，不得在代码里另立一份

#### Scenario: 敏感列被裁
- **WHEN** 结果集投影中引用了敏感级别不在身份允许集合内的列
- **THEN** 该列被裁掉，且先推 `scope_notice` 帧再推 `result` 帧

#### Scenario: 有权角色不裁
- **WHEN** 身份允许集合包含该列的敏感级别（如含 `cost`）且结果引用该列
- **THEN** 列完整返回，不推 `scope_notice`

#### Scenario: 未知角色默认拒绝
- **WHEN** 身份允许集合为空，或列引用了未授予任何级别的敏感列
- **THEN** 视为不可见并裁掉（结构性默认拒绝），不因"角色未登记"而放行

### Requirement: 指标级：不可见即不召回 [L1]
指标级权限 SHALL 在 `filter_metric` 阶段按角色剔除不可见指标，且不得静默替换。

- 可见性判据：`identity.role` 是否出现在 `metric_info.visible_roles` 中
- 部分不可见 → 剔除，并把被剔指标名记入 state
- **全部不可见** → 返回 `clarify`（澄清），不生成 SQL
- 不得静默换成别的指标

#### Scenario: 不可见指标走澄清
- **WHEN** 当前角色请求的指标全部不在其 `visible_roles` 内（如 `franchisee` 问毛利率）
- **THEN** 返回澄清话术，不静默替换成其它指标，不生成 SQL

#### Scenario: 部分可见时保留可见项
- **WHEN** 请求多个指标，其中部分不在 `visible_roles` 内
- **THEN** 只保留可见的，被剔指标名记入 state
