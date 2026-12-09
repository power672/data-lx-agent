# 设计：语义槽解析

## 1. 节点契约

### 1.1 resolve_org

- 位置：`guard_intent` 之后、`extract_keywords` 之前
- 不调用 LLM；一次 `dim_org` 查询（可按名称取，命中多行时取 level 最小者）

输出（写入 state，新增字段 `org_scope: Optional[dict]`）：

| 字段 | 说明 |
|---|---|
| org_id | 如 `R01` / `R03-P07` / `R03-P07-长沙` |
| org_name | 如 `华东` / `湖南` / `长沙` |
| org_type | 总部 / 大区 / 省区 / 城市 |
| level | 1–4 |
| path_prefix | 如 `/HQ/R01/` |
| matched_by | `org` 或 `store` |

未命中 → 返回 `{}`（不写 org_scope），stage 输出「未识别组织范围」。

### 1.2 resolve_time

- 位置：`resolve_org` 之后
- 不调用 LLM；日期换算用标准库，不查库（周键由 `dim_date` 之外的计算得出，
  与 `dim_date.week_key` 的 ISO 规则一致）

输出（写入 state，新增字段 `time_range: Optional[dict]`）：

| 字段 | 说明 |
|---|---|
| granularity | day / week / month / year_ytd |
| week_key | 如 `2026-W49`（granularity=week 时） |
| month_key | 如 `2026-11` |
| year_key | 如 `2026` |
| start / end | `yyyyMMdd` 整数，闭区间 |
| compare_with | 暂恒为 None（同比属后续） |

未命中 → 返回 `{}`。

## 2. 词表（首版 8 个 + 组织词）

### 2.1 时间词

| 词 | granularity | 规则（as_of 为基准日） |
|---|---|---|
| 本周 / 这周 | week | 本周一 ~ as_of |
| 上周 | week | 上个自然周一 ~ 周日 |
| 本月 / 这个月 | month | 本月 1 日 ~ as_of |
| 上月 | month | 上个自然月 1 日 ~ 月末 |
| 今年 / 年初至今 / YTD | year_ytd | 1 月 1 日 ~ as_of |
| 最近 7 天 | day | as_of−6 ~ as_of |
| 最近 30 天 | day | as_of−29 ~ as_of |
| 去年同期 | year_ytd（标记） | 去年 1 月 1 日 ~ 去年同日（首版只做提示，不注入硬约束） |

周一律 ISO 8601（周一至周日，跨年归属按 ISO）。

### 2.2 组织词来源

不在代码里硬编码名单，**从 `dim_org` 读取** `org_name`（level 2–4）构建词表，
按名称长度降序匹配（"湖南省" 优先于 "湖南"）。

## 3. 注入方式

在 `add_extra_context` 之后、`generate_sql` 之前，把两段结构化文本拼进上下文：

```
组织范围：华东（大区，level 2）
门店筛选条件：JOIN dim_store s ON ... JOIN dim_org o ON s.org_id = o.org_id
AND o.path LIKE '/HQ/R01/%'
注意：不得用 dim_org.parent_id 过滤门店。

时间范围：上周（2026-W49），20261130 ~ 20261206
统计请用 dim_date.week_key = '2026-W49'，不要用 date_id 区间近似。
```

两段只在对应解析成功时出现；都失败时上下文与变更前完全一致。

## 4. eval 的时间基准（新增可选字段）

`QuerySchema` 增加**可选**字段 `as_of`（`yyyyMMdd` 字符串），未传时用服务端时钟。
eval 每条用例传 `as_of`，保证"上周"可复现。
这是 query-api 的 L1 扩展（只增可选字段，不改既有字段语义），
需在 `openspec/specs/query-api.md` 的扩展节登记一行。

## 5. graph-manifest.yaml

15 个节点，顺序：
guard_intent → resolve_org → resolve_time → extract_keywords
→ {recall_column, recall_metric, recall_value} → merge_retrieved_info
→ {filter_table, filter_metric} → add_extra_context → generate_sql
→ validate_sql →（execute_sql | correct_sql → validate_sql）

每节点声明 `name / reads / writes / invariants`，示例：

```yaml
- name: resolve_org
  reads: [query]
  writes: [org_scope]
  invariants: [不调用 LLM, 单次耗时 < 50ms, 未命中不写 state]
```

15 个节点全部按同一格式声明。字段含义：reads = 从 state 读取的键，
writes = 写入的键，invariants = 必须成立的不变量。

| 节点 | reads | writes | invariants |
|---|---|---|---|
| guard_intent | query | blocked_reason | 入口；不调 LLM |
| resolve_org | query | org_scope | 不调 LLM；未命中不写 state |
| resolve_time | query, as_of | time_range | 不调 LLM；未命中不写 state |
| extract_keywords | query | keywords | 不调 LLM |
| recall_column | keywords | retrieved_columns | 调 embedding + Qdrant |
| recall_metric | keywords | retrieved_metrics | 调 embedding + Qdrant |
| recall_value | keywords | retrieved_values | 调 ES |
| merge_retrieved_info | retrieved_columns, retrieved_metrics, retrieved_values | table_infos, metric_infos | 不调 LLM |
| filter_table | table_infos | table_infos | 调 LLM |
| filter_metric | metric_infos | metric_infos | 调 LLM |
| add_extra_context | org_scope, time_range, query | date_info, db_info | 不调 LLM |
| generate_sql | query, table_infos, metric_infos, date_info, db_info, org_scope, time_range | sql | 调 LLM |
| validate_sql | sql | error, blocked_reason | 调 dw EXPLAIN；不解析即拒绝 |
| correct_sql | sql, error | sql, retry_count | 调 LLM；上限 3 次 |
| execute_sql | sql | result | 只读；白名单拦截 |

校验脚本读取 manifest 的节点名集合，与 graph.py 中 add_node 的实参集合比对，
数量或名称不一致即退出码 1。

## 6. 新增 3 条用例（gold SQL）

| id | 问句 | judge | known_fail |
|---|---|---|---|
| C11 | 湖南省 2026 年 11 月销售额多少 | exact | false |
| C12 | 长沙 2026 年 11 月销售额多少 | exact | false |
| C13 | 今年销售额多少 | exact | false |

C11 gold：

```sql
SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
JOIN dw.dim_store s ON f.store_id=s.store_id
JOIN dw.dim_org o ON s.org_id=o.org_id
WHERE o.path LIKE '/HQ/R03/R03-P07/%' AND f.date_id BETWEEN 20261101 AND 20261130;
```

C12 gold：

```sql
SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
JOIN dw.dim_store s ON f.store_id=s.store_id
JOIN dw.dim_org o ON s.org_id=o.org_id
WHERE o.path LIKE '/HQ/R03/R03-P07/R03-P07-长沙/%'
AND f.date_id BETWEEN 20261101 AND 20261130;
```

C13 gold（as_of = 2026-12-09）：

```sql
SELECT ROUND(SUM(order_amount),2) FROM dw.fact_order
WHERE date_id BETWEEN 20260101 AND 20261209;
```

C09 的 known_fail 在验收通过后改为 false。

## 7. 验收命令

```
cd data-lx-agent
uv run python -m app.scripts.check_graph_manifest
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C11,C12,C13
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml
```
