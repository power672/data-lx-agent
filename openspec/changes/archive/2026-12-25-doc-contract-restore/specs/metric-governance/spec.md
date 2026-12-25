## MODIFIED Requirements

### Requirement: 验收标准

验收标准 SHALL 由下列 5 条构成。

- [ ] `metric_info` 的**启用数 = 配置 `meta_config_chain.yaml` 中 `enabled: true` 的条数**，停用项均有非空 `disabled_reason`；**启用/停用数与配置零偏差**——多一个或少一个都算不合格
- [ ] 每个启用指标有 gold SQL 与至少 1 条评测用例
- [ ] 提示词中不含任何口径公式（grep 检查）
- [ ] 代码中不含指标公式（grep 检查 `SUM(` 出现在非 SQL 上下文的硬编码）
- [ ] 改口径后评测全过且 version 递增

#### Scenario: 五项逐条可验

- **WHEN** 执行基线验收
- **THEN** 上列 5 条逐条可复现

#### Scenario: 启停数量不作为验收判据

- **WHEN** 验收 `metric_info` 的启用/停用数
- **THEN** **不校验写死的数字**，而是与 `conf/meta_config_chain.yaml` 中 `metrics[].enabled` 的实际条数逐项比对，**零偏差**才算通过
- **AND** 本契约不复制具体数字：数字随配置变动，写进契约必然过期。当前值见 `roadmap/11`，唯一来源是配置文件本身
