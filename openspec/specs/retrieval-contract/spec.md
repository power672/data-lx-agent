# 基线契约 · 检索与召回（retrieval-contract）

> 版本 2026-12。落地 project.md 约束 C4（三路召回缺一不可）。
> 本契约约束**召回参数与融合规则**，不约束具体实现细节。

## Purpose
检索与召回 SHALL 以固定参数与固定融合规则从三路取回元数据，
且任一路失败时可观测、可降级、不中断整轮查询。

## Requirements

### Requirement: 三路召回参数（当前值） [L1]
三路召回参数 SHALL 以本节表格为唯一当前值，改动须走变更规则。

| 路 | 存储 | 参数 | 当前值 | 定义位置 |
|---|---|---|---|---|
| 字段向量 | Qdrant | score_threshold / limit | 0.6 / 5 | `column_qdrant_repository.search` |
| 指标向量 | Qdrant | score_threshold / limit | 0.6 / 20 | `metric_qdrant_repository.search` |
| 维度取值 | Elasticsearch | threshold / limit | 0.6 / 5 | `value_es_repository.search` |

召回方式：每个**扩展关键词**各执行一次检索，结果为多关键词结果的并集，
再按 id 去重。故实际条数不可预知，上限为「关键词数 × limit」。

#### Scenario: 参数漂移可追溯
- **GIVEN** 有人把字段召回的 limit 从 5 改成 10
- **WHEN** 提交
- **THEN** 本表参数同步更新，并附三轮评测结果

### Requirement: 三路缺一不可 [L0]
三路召回 SHALL 各自产出结果，缺任意一路都不构成完整召回。

三路各自产出结果，缺任意一路都不构成完整召回。
任一路异常必须记日志并在 stage 中体现，不得静默跳过。

**异常隔离约定（2026-12-10 落地）**

三条召回路径各自 try/except；单路异常时记 warning 日志、
推送 stage「<路由>召回失败，已跳过」、返回空列表，
其余两路照常返回，整轮不失败。
已知：ES 停机时降级耗时约 7.5 秒（未配置短连接超时）。

#### Scenario: 单路失败不静默
- **GIVEN** ES 不可用
- **WHEN** 执行召回
- **THEN** 该路记 warn 日志，stage 中可见，字段与指标两路仍正常返回

### Requirement: 融合规则 [L1]
融合规则 SHALL 按 id 或名称去重，并把三路结果分别存放、互不覆盖。

- 字段：按 column id 去重，保留先到者；同字段的 examples 取并集，不重复追加
- 指标：按 metric name 去重
- 维度取值：按 (column_id, value) 去重
- 三路结果分别存放在 state 的 retrieved_columns / retrieved_metrics /
  retrieved_values 三个字段，互不覆盖

#### Scenario: 三路结果互不覆盖
- **WHEN** 三路同时返回结果
- **THEN** 分别落在 retrieved_columns / retrieved_metrics / retrieved_values，互不覆盖

### Requirement: 变更规则 [L0]
参数变更 SHALL 先跑三轮护栏并留下记录，再单独提交。

调整任一参数（score_threshold / threshold / limit）必须：

1. 跑全量护栏 `--runs 3`，**非 `known_fail` 用例每轮全过**；任一轮失败即阻断；结果记入本表
2. 在本表记录改动日期与原因
3. 单独提交，不与其他改动混合

#### Scenario: 参数变更流程
- **WHEN** 调整 score_threshold / threshold / limit 中任一项
- **THEN** 三轮均无非 `known_fail` 用例失败、记录日期与原因、单独提交

#### Scenario: 单轮掉一条即阻断
- **GIVEN** 全量护栏中有 1 条非 `known_fail` 用例在某一轮失败
- **WHEN** 判定本轮是否通过
- **THEN** 该轮不通过，参数变更被阻断
- **AND** 不存在「允许掉 1 条」的容差（该容差已于 2026-12-16 从 `eval-contract` 删除，原文注明「该规则不得恢复」）

### Requirement: 已知边界
已知边界 SHALL 如实登记未实现项，不得把未实现当作已实现。

- 未实现 rerank 重排（M3）
- 未实现向量分与全文分的加权融合（M3）
- 关键词扩展由 LLM 生成，数量不固定

#### Scenario: rerank 未实现
- **WHEN** 询问或要求 rerank 重排
- **THEN** 如实回复 M3 未实现，不假装已有重排
