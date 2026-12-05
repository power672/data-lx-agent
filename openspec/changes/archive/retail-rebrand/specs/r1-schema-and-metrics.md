# Spec: R1 表结构与指标口径

## 表结构（7 张）

### dim_date
```sql
date_id int primary key, year int, quarter varchar(2), month int, day int,
weekday varchar(10), is_weekend tinyint
```

### dim_region（5 大区）
```sql
region_id varchar(20) primary key, region_name varchar(50),
province varchar(50), country varchar(50)
```

### dim_customer（500）
```sql
customer_id varchar(20) primary key, customer_name varchar(50), gender varchar(10),
member_level varchar(20), register_date int, city varchar(50)
```

### dim_product（30）
```sql
product_id varchar(20) primary key, product_name varchar(200),
category varchar(50), brand varchar(50), unit_price float
```

### dim_store（16）
```sql
store_id varchar(20) primary key, store_name varchar(100), city varchar(50),
region_id varchar(20), store_type varchar(20), open_date int
```

### dim_channel（4）
```sql
channel_id varchar(20) primary key, channel_name varchar(50), channel_type varchar(20)
```

### fact_order（5000）
```sql
order_id varchar(30) primary key, customer_id varchar(20), product_id varchar(20),
store_id varchar(20), channel_id varchar(20), date_id int, region_id varchar(20),
order_quantity int, order_amount float
```

## 六个指标口径

| 指标 | id | 口径定义 | 单位 | 关联字段 |
|---|---|---|---|---|
| 销售额（GMV） | gmv | SUM(fact_order.order_amount) | 元 | order_amount |
| 客单价（AOV） | aov | SUM(order_amount) / COUNT(DISTINCT order_id) | 元 | order_amount |
| 订单量 | order_count | COUNT(DISTINCT order_id) | 单 | order_id |
| 客流人数 | customer_count | COUNT(DISTINCT customer_id) | 人 | customer_id |
| 复购率 | repurchase_rate | 下单≥2次会员数 / 下单会员总数 | % | customer_id, order_id |
| 品类渗透率 | category_penetration | 购买该品类会员数 / 全部下单会员数 | % | product_id, category |

## 口径书写要求

- 每个指标在 meta_config.yaml 中部必须有：name、description、relevant_columns、alias
- **口径表达式与单位直接写入 description 文本**（如「口径 SUM(order_amount)，单位：元」），
  不新增 formula/unit 结构字段——避免改动 MetricConfig 数据类与 metric_info 表结构；
  后续 semantic-slots 变更再正式建模
- 别名必须覆盖业务口语

## 验收标准

- [ ] 7 张表全部存在，字段与本文一致
- [ ] `meta_config.yaml` 中 6 个指标均含 formula 与 unit
- [ ] 别名覆盖表中所列同义词
- [ ] `column_metric` 关联数 ≥ 6
