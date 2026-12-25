## MODIFIED Requirements

### Requirement: 验收标准
验收标准 SHALL 由下列 5 条构成。

- [ ] `metric_info` 中停用项均有非空 `disabled_reason`（**不写条数**——启用/停用数随库存数据到位而变，2026-12-24 实测 17 / 7）
- [ ] 每个启用指标有 gold SQL 与至少 1 条评测用例
- [ ] 提示词中不含任何口径公式（grep 检查）
- [ ] 代码中不含指标公式（grep 检查 `SUM(` 出现在非 SQL 上下文的硬编码）
- [ ] 改口径后评测全过且 version 递增

#### Scenario: 五项逐条可验
- **WHEN** 执行基线验收
- **THEN** 上列 5 条逐条可复现

#### Scenario: 启停数量不作为验收判据
- **WHEN** 验收 `metric_info`
- **THEN** 只校验「每个停用项都有 `disabled_reason`」，不校验启用/停用的具体数量
- **AND** 启用/停用的当前值见 `roadmap/11`，不在本契约中固定

### Requirement: 链式模型元数据范围

元数据 SHALL 覆盖 `dw` 库 **14 张链式表中的 10 张**（`fact_target` /
`snapshot_inventory` / `ads_store_week` / `dws_store_cate_day` 不入元数据）
与 24 个指标。

**表数量与指标总数是造数时的设计常量**（`meta.table_info` = 10、
`meta.metric_info` = 24），它们不随指标启停而变；**启用/停用数量不在本契约中规定**。

#### Scenario: 停用项可解释
- **GIVEN** 若干指标依赖尚未造数的数据源
- **WHEN** 导入元数据
- **THEN** 它们 enabled=false 且 disabled_reason 写明缺什么数据

#### Scenario: dw 表未全量入元数据
- **GIVEN** `dw` 库有 14 张链式表（`init_chain_tables.py` 建表清单）
- **WHEN** 校验 `meta_config_chain.yaml` 的 `tables:`
- **THEN** 恰好 10 张，且缺的 4 张正是 `fact_target` / `snapshot_inventory` /
  `ads_store_week` / `dws_store_cate_day`
