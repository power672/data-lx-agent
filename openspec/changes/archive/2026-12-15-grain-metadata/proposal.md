# Proposal

## Why

C13「今年销售额」曾生成 `JOIN dim_date ON month_key`，得 788,908,743.58，
正确值 42,574,003.24——放大 18.53 倍。

原因是 `dim_date` 为日粒度（30 行覆盖 2026-11-09 ~ 2026-12-08），
`month_key` 只是它的属性而非唯一键；按月键 JOIN 使每条月行乘以该月天数。

现有守卫全部放行：AST 守卫查的是只读/单语句/笛卡尔积，
EXPLAIN 查的是语法与对象，辖域注入查的是行范围——**扇出是合法 SQL**。

已实测复现（2026-12-15）：用 200 行 × 扇出 = 3000 行，金额放大 18.53 倍。

## What Changes

- 新建 `conf/grain.yaml`：14 张链式表各声明 `grain`（一行代表什么）
  与 `unique`（唯一键，复合键用列表）
- 新建 `app/agent/fanout_guard.py`：解析 JOIN，判定连接键是否在右表 `unique` 内
- 接入 `validate_sql`：判定为扇出时返回 error（不走 fatal_error，保持可重试）

**放配置文件而非 `meta.column_info` 的理由**：
`meta_knowledge_service.build()` 每次都会 `truncate_all()` 再从
information_schema 重建 `column_info` / `table_info` / `metric_info`。
人手标注的粒度会被下一次重建清空。**配置文件是声明，数据库表是缓存。**

## What Does Not Change

- 不改 SQL 生成逻辑与提示词
- 不改 18 条评测用例与 gold_sql
- 不改基线

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 17 条 gold_sql 过 fanout_guard | 0 警告（已预演确认） |
| 2 | C13 的错误写法（JOIN dim_date ON month_key） | 报扇出，点名 dim_date 与 month_key |
| 3 | `JOIN dim_product ON category_l1` | 报扇出 |
| 4 | 未在 grain.yaml 声明的表被 JOIN | 报扇出（未知不等于安全） |
| 5 | C13 的错误 SQL 走图 | 被 validate_sql 拒绝，文案含「扇出」与表名 |
| 6 | 全量评测 18 条 | 记录结果（可能不再是 18/18，见 Risks） |
| 7 | pytest / 探针七条 / 自检 | 不退化 |

## Risks

| 风险 | 对冲 |
|---|---|
| 误杀合法 JOIN | 已用 17 条 gold_sql 预演：0 误杀。新增用例需同步声明 grain |
| C13 生成错误 SQL 时被拦，评测结果从"数值错"变成"被拒" | **两种都是 FAIL，但原因不同**：`judge: exact` 分不出。verification 里必须写清，否则将来看到 17/18 会以为没变化 |
| grain.yaml 与 dw 实际唯一键漂移 | 加测试 `test_unique_matches_db`：从 information_schema 读实际唯一键逐表比对 |

### 事实来源（2026-12-15 实查）

| 表 | unique | grain |
|---|---|---|
| ads_store_month | store_id, month_key | 门店×月 |
| ads_store_week | store_id, week_key | 门店×周 |
| dws_store_day | store_id, date_id | 门店×日 |
| dws_store_cate_day | store_id, category_l1, date_id | 门店×品类×日 |
| fact_order | order_id | 订单 |
| fact_order_line | id | 订单行 |
| fact_target | store_id, month_key | 门店×月目标 |
| snapshot_inventory | store_id, product_id, dt | 门店×SKU×日快照 |
| dim_date | **date_id**（month_key 非唯一） | 日 |
| dim_store | store_id | 门店 |
| dim_org | org_id | 组织节点 |
| dim_product | product_id | SKU |
| dim_member | member_id | 会员 |
| dim_channel | channel_id | 渠道 |

> **「正确值 42,574,003.24」的口径**：它来自 C13 的 gold_sql
> （`FROM dw.fact_order WHERE date_id BETWEEN 20260101 AND 20261209`）。
> 而实验中的扇出 SQL 用的是 `ads_store_month`（200 行 = 2026-11 + 2026-12 各 100 行）。
> 两者数值相同，是因为 dw 的数据只覆盖 11 月与 12 月初——
> 并非「ads_store_month 覆盖全年」。
> 引用「18.53 倍」时，正确的表述是「同一口径下，扇出后是未扇出的 18.53 倍」。
