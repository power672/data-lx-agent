# 基线契约 · 检索与召回（retrieval-contract）

> 版本 2026-12。落地 project.md 约束 C4（三路召回缺一不可）。
> 本契约约束**召回参数与融合规则**，不约束具体实现细节。

## 1. [L1] 三路召回参数（当前值）

| 路 | 存储 | 参数 | 当前值 | 定义位置 |
|---|---|---|---|---|
| 字段向量 | Qdrant | score_threshold / limit | 0.6 / 5 | `column_qdrant_repository.search` |
| 指标向量 | Qdrant | score_threshold / limit | 0.6 / 20 | `metric_qdrant_repository.search` |
| 维度取值 | Elasticsearch | threshold / limit | 0.6 / 5 | `value_es_repository.search` |

召回方式：每个**扩展关键词**各执行一次检索，结果为多关键词结果的并集，
再按 id 去重。故实际条数不可预知，上限为「关键词数 × limit」。

## 2. [L0] 三路缺一不可（status: 已实现 2026-12-10）

三路各自产出结果，缺任意一路都不构成完整召回。
任一路异常必须记日志并在 stage 中体现，不得静默跳过。

**异常隔离约定（2026-12-10 落地）**

三条召回路径各自 try/except；单路异常时记 warning 日志、
推送 stage「<路由>召回失败，已跳过」、返回空列表，
其余两路照常返回，整轮不失败。
已知：ES 停机时降级耗时约 7.5 秒（未配置短连接超时）。

## 3. [L1] 融合规则

- 字段：按 column id 去重，保留先到者；同字段的 examples 取并集，不重复追加
- 指标：按 metric name 去重
- 维度取值：按 (column_id, value) 去重
- 三路结果分别存放在 state 的 retrieved_columns / retrieved_metrics /
  retrieved_values 三个字段，互不覆盖

## 4. [L0] 变更规则

调整任一参数（score_threshold / threshold / limit）必须：

1. 跑 13 条护栏三轮，单轮不得低于 12/13
2. 在本表记录改动日期与原因
3. 单独提交，不与其他改动混合

## 5. Scenario: 参数漂移可追溯

- Given 有人把字段召回的 limit 从 5 改成 10
- When 提交
- Then 本表参数同步更新，并附三轮评测结果

## 6. Scenario: 单路失败不静默

- Given ES 不可用
- When 执行召回
- Then 该路记 warn 日志，stage 中可见，字段与指标两路仍正常返回

## 7. 已知边界

- 未实现 rerank 重排（M3）
- 未实现向量分与全文分的加权融合（M3）
- 关键词扩展由 LLM 生成，数量不固定
