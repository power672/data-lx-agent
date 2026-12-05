# Spec: E1 评测用例集

## 用例结构

```yaml
- id: F1                 # 唯一编号，分类前缀 + 序号
  category: filter       # filter | aggregate | group | join | time | edge
  question: 华东区2025年的销售额是多少？
  judge: single          # single | rows | top1 | empty
  gold_sql: >            # 标准 SQL，只允许 SELECT
    ...
```

## 判定规则

| judge | 规则 |
|---|---|
| `single` | 期望与实际的唯一数值相对误差 ≤ 0.5%（期望为 0 时要求绝对值 ≤ 0.01） |
| `rows` | 期望结果为 {(维度值, 数值)} 映射；实际结果中需找到对应维度列与数值列，逐项比对；行数或维度缺失即失败 |
| `top1` | 期望第一行的维度值 == 实际第一行的维度值 |
| `empty` | 期望无行或全为 null；实际结果为空数组或全 null 即通过 |

## 用例清单（26 条）

以下内容**原样写入** `data-lx-agent/eval/cases.yaml`：

```yaml
- id: F1
  category: filter
  judge: single
  question: 华东区2025年的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_region r ON f.region_id=r.region_id WHERE r.region_name='华东'

- id: F2
  category: filter
  judge: single
  question: 华南区2025年的订单量是多少？
  gold_sql: >
    SELECT COUNT(DISTINCT f.order_id) FROM dw.fact_order f
    JOIN dw.dim_region r ON f.region_id=r.region_id WHERE r.region_name='华南'

- id: F3
  category: filter
  judge: single
  question: 华北区的客单价是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount)/COUNT(DISTINCT f.order_id),2) FROM dw.fact_order f
    JOIN dw.dim_region r ON f.region_id=r.region_id WHERE r.region_name='华北'

- id: F4
  category: filter
  judge: single
  question: 华中区的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_region r ON f.region_id=r.region_id WHERE r.region_name='华中'

- id: F5
  category: filter
  judge: single
  question: 西南区的订单量是多少？
  gold_sql: >
    SELECT COUNT(DISTINCT f.order_id) FROM dw.fact_order f
    JOIN dw.dim_region r ON f.region_id=r.region_id WHERE r.region_name='西南'

- id: A1
  category: aggregate
  judge: single
  question: 2025年全国的销售额是多少？
  gold_sql: SELECT ROUND(SUM(order_amount),2) FROM dw.fact_order

- id: A2
  category: aggregate
  judge: single
  question: 2025年的客单价是多少？
  gold_sql: SELECT ROUND(SUM(order_amount)/COUNT(DISTINCT order_id),2) FROM dw.fact_order

- id: A3
  category: aggregate
  judge: single
  question: 2025年的总订单量是多少？
  gold_sql: SELECT COUNT(DISTINCT order_id) FROM dw.fact_order

- id: A4
  category: aggregate
  judge: single
  question: 2025年的复购率是多少？
  gold_sql: >
    SELECT ROUND(SUM(c>=2)/COUNT(*)*100,2) FROM
    (SELECT customer_id, COUNT(*) c FROM dw.fact_order GROUP BY customer_id) t

- id: G1
  category: group
  judge: rows
  question: 各品类的销售额分布如何？
  gold_sql: >
    SELECT p.category, ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_product p ON f.product_id=p.product_id
    GROUP BY p.category ORDER BY 2 DESC

- id: G2
  category: group
  judge: top1
  question: 销售额最高的品类是哪个？
  gold_sql: >
    SELECT p.category, ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_product p ON f.product_id=p.product_id
    GROUP BY p.category ORDER BY 2 DESC LIMIT 1

- id: G3
  category: group
  judge: rows
  question: 各大区的销售额排名如何？
  gold_sql: >
    SELECT r.region_name, ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_region r ON f.region_id=r.region_id
    GROUP BY r.region_name ORDER BY 2 DESC

- id: G4
  category: group
  judge: rows
  question: 各渠道的订单量分布如何？
  gold_sql: >
    SELECT ch.channel_name, COUNT(DISTINCT f.order_id) FROM dw.fact_order f
    JOIN dw.dim_channel ch ON f.channel_id=ch.channel_id
    GROUP BY ch.channel_name ORDER BY 2 DESC

- id: G5
  category: group
  judge: top1
  question: 销售额最高的门店是哪个？
  gold_sql: >
    SELECT s.store_name, ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_store s ON f.store_id=s.store_id
    GROUP BY s.store_name ORDER BY 2 DESC LIMIT 1

- id: J1
  category: join
  judge: single
  question: 钻石会员贡献了多少销售额？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_customer c ON f.customer_id=c.customer_id WHERE c.member_level='钻石'

- id: J2
  category: join
  judge: single
  question: 黄金会员的订单量是多少？
  gold_sql: >
    SELECT COUNT(DISTINCT f.order_id) FROM dw.fact_order f
    JOIN dw.dim_customer c ON f.customer_id=c.customer_id WHERE c.member_level='黄金'

- id: J3
  category: join
  judge: single
  question: 生鲜品类的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_product p ON f.product_id=p.product_id WHERE p.category='生鲜'

- id: J4
  category: join
  judge: single
  question: 第三方平台的客单价是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount)/COUNT(DISTINCT f.order_id),2) FROM dw.fact_order f
    JOIN dw.dim_channel ch ON f.channel_id=ch.channel_id WHERE ch.channel_name LIKE '%第三方%'

- id: T1
  category: time
  judge: single
  question: 2025年第三季度的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_date d ON f.date_id=d.date_id WHERE d.quarter='Q3'

- id: T2
  category: time
  judge: single
  question: 2025年11月的订单量是多少？
  gold_sql: >
    SELECT COUNT(DISTINCT f.order_id) FROM dw.fact_order f
    JOIN dw.dim_date d ON f.date_id=d.date_id WHERE d.month=11

- id: T3
  category: time
  judge: rows
  question: 2025年第一季度和第四季度哪个销售额更高？
  gold_sql: >
    SELECT d.quarter, ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_date d ON f.date_id=d.date_id
    WHERE d.quarter IN ('Q1','Q4') GROUP BY d.quarter ORDER BY 2 DESC

- id: T4
  category: time
  judge: single
  question: 2025年6月的客单价是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount)/COUNT(DISTINCT f.order_id),2) FROM dw.fact_order f
    JOIN dw.dim_date d ON f.date_id=d.date_id WHERE d.month=6

- id: E1
  category: edge
  judge: empty
  question: 2024年的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_date d ON f.date_id=d.date_id WHERE d.year=2024

- id: E2
  category: edge
  judge: empty
  question: 2026年的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_date d ON f.date_id=d.date_id WHERE d.year=2026

- id: E3
  category: edge
  judge: empty
  question: 母婴品类的销售额是多少？
  gold_sql: >
    SELECT ROUND(SUM(f.order_amount),2) FROM dw.fact_order f
    JOIN dw.dim_product p ON f.product_id=p.product_id WHERE p.category='母婴'

- id: E4
  category: edge
  judge: single
  question: 2026年的订单量是多少？
  gold_sql: >
    SELECT COUNT(DISTINCT f.order_id) FROM dw.fact_order f
    JOIN dw.dim_date d ON d.date_id=f.date_id WHERE d.year=2026
```

## 验收标准

- [ ] cases.yaml 恰好 26 条
- [ ] 六类数量：filter 5 / aggregate 4 / group 5 / join 4 / time 4 / edge 4
- [ ] 每条都有 id/category/judge/question/gold_sql
- [ ] 所有 gold_sql 均为 SELECT
