# 设计：链式模型知识库重建（M0-5）

> 依赖 B3（`metric_info` 已含 7 个扩展列）。本文给出**可直接落成 YAML 的规格**。
> 角色标记：`PK` 主键 / `FK` 外键 / `M` 度量 / `D` 维度。

---

## 1. 元数据 10 张表（只放这 10 张）

| # | 表 | 字段与角色 | 用途 |
|---|---|---|---|
| 1 | `dim_org` | `org_id`(PK) `org_name`(D) `org_type`(D) `parent_id`(FK) `path`(D) `level`(D) | 组织树，"华东/湖南/我辖区" |
| 2 | `dim_store` | `store_id`(PK) `store_name`(D) `org_id`(FK) `city`(D) `store_type`(D) `area_sqm`(M) `open_date`(D) `close_date`(D) `status`(D) | 单店、加盟/直营、SSSG |
| 3 | `dim_product` | `product_id`(PK) `sku`(D) `product_name`(D) `category_l1`(D) `category_l2`(D) `brand`(D) `is_private_label`(D) `unit_price`(M) `cost_price`(M) | 品类结构、自有品牌 |
| 4 | `dim_member` | `member_id`(PK) `member_name`(D) `member_level`(D) `register_date`(D) | 来客数、会员渗透 |
| 5 | `dim_date` | `date_id`(PK) `year`(D) `quarter`(D) `month`(D) `day`(D) `weekday`(D) `week_key`(D) `month_key`(D) `year_key`(D) `is_weekend`(D) `is_holiday`(D) `is_promotion`(D) | 周/月/年口径的物理载体 |
| 6 | `dim_channel` | `channel_id`(PK) `channel_name`(D) `channel_type`(D) | 渠道占比 |
| 7 | `fact_order` | `order_id`(PK) `store_id`(FK) `date_id`(FK) `channel_id`(FK) `member_id`(FK) `order_amount`(M) `order_qty`(M) `discount_amount`(M) | 明细下钻入口 |
| 8 | `fact_order_line` | `order_id`(FK) `line_no`(D) `product_id`(FK) `store_id`(FK) `date_id`(FK) `category_l1`(D) `qty`(M) `amount`(M) | SKU 级分析 |
| 9 | `dws_store_day` | `store_id`(FK) `date_id`(FK) `gmv`(M) `orders`(M) `customers`(M) `qty`(M) `sku_cnt`(M) `cost`(M) | **问数主力表** |
| 10 | `ads_store_month` | `store_id`(FK) `month_key`(FK) `gmv`(M) `orders`(M) `customers`(M) `aov`(M) | 达成率、月排名 |

**不进元数据的 4 张**：`ads_store_week`（指标说明里指引用它）、`dws_store_cate_day`、`fact_target`、`snapshot_inventory`。
理由：周/月查询可由 `dim_date` 键 + `dws_store_day` 聚合；目标表与库存表通过指标口径间接引用，避免稀释召回。

---

## 2. 别名规则（`alias` 字段）

| 对象 | 别名示例 | 是否 `sync: true`（进 ES） |
|---|---|---|
| 组织/城市 | 华东/华东大区；长沙/星城 | ✅ |
| 门店属性 | 加盟店/加盟；直营店 | ✅ |
| 品类 | 辣条/辣味零食；饮料/饮品 | ✅ |
| 会员等级 | 钻石/钻卡；黄金 | ✅ |
| 渠道 | 外卖/线上；门店收银/到店 | ✅ |
| 日期键 | 上周/周一至周日；上月 | ❌（由时间解析负责） |
| 度量字段 | 销售额/营业额/GMV | ❌（指标负责） |

> 规则：**枚举型维度同步进 ES，数值列与日期键不同步**——否则 ES 里塞满无意义的数字。

---

## 3. 24 个指标（20 启用 / 4 停用）

> 公式里的 `f`=`fact_order`，`l`=`fact_order_line`，`d`=`dws_store_day`，`s`=`dim_store`。

| # | 指标 | 口径公式 | 单位 | 粒度 | 可见角色 | 状态 |
|---|---|---|---|---|---|---|
| 1 | 销售额 GMV | `SUM(f.order_amount)` | 元 | 日/周/月/年 | 全部（含 franchisee） | ✅ |
| 2 | 订单量 | `COUNT(DISTINCT f.order_id)` | 单 | 同上 | 全部 | ✅ |
| 3 | 客单价 AOV | `SUM(f.order_amount)/COUNT(DISTINCT f.order_id)` | 元 | 同上 | 全部 | ✅ |
| 4 | 来客数 | `COUNT(DISTINCT f.member_id)` | 人 | 同上 | 全部 | ✅ |
| 5 | 连带率 | `SUM(f.order_qty)/COUNT(DISTINCT f.order_id)` | 件/单 | 同上 | 全部 | ✅ |
| 6 | 单店日均 GMV | `SUM(d.gmv)/COUNT(DISTINCT d.store_id)/COUNT(DISTINCT d.date_id)` | 元 | 日/月 | hq,region,area,supervisor,store | ✅ |
| 7 | 坪效 | `SUM(d.gmv)/SUM(s.area_sqm)/COUNT(DISTINCT d.date_id)` | 元/㎡ | 日/月 | hq,region,area | ✅ |
| 8 | 折扣率 | `SUM(f.discount_amount)/SUM(f.order_amount+f.discount_amount)` | % | 日/月 | hq,region,area | ✅ |
| 9 | 品类占比 | `SUM(l.amount)/SUM(SUM(l.amount)) OVER ()`（按 `category_l1` 分组） | % | 周/月 | hq,region,area,supervisor | ✅ |
| 10 | 自有品牌占比 | `SUM(CASE WHEN p.is_private_label=1 THEN l.amount ELSE 0 END)/SUM(l.amount)` | % | 月 | hq | ✅ |
| 11 | 会员渗透率 | `COUNT(DISTINCT CASE WHEN f.member_id IS NOT NULL THEN f.order_id END)/COUNT(DISTINCT f.order_id)` | % | 月 | hq,region,area | ✅ |
| 12 | 渠道占比 | `SUM(f.order_amount) OVER (PARTITION BY c.channel_type)/SUM(SUM(f.order_amount)) OVER ()` | % | 月 | hq,region | ✅ |
| 13 | 同店增长 SSSG | `本期可比门店 GMV / 去年同期可比门店 GMV − 1`（可比=两期均营业） | % | 月/年 | hq,region,area | ✅ |
| 14 | 周环比 WoW | `本周 GMV / 上周 GMV − 1` | % | 周 | 全部 | ✅ |
| 15 | 月同比 YoY | `本月 GMV / 去年同月同期日 GMV − 1`（**可比日**） | % | 月 | 全部 | ✅ |
| 16 | YTD 累计 | `SUM(f.order_amount) WHERE date_id BETWEEN 年初 AND 今日` | 元 | 年 | 全部 | ✅ |
| 17 | 达成率 | `SUM(d.gmv)/SUM(t.target_gmv)`（`fact_target` 按月） | % | 月 | hq,region,area,store | ✅ |
| 18 | 店均月销排名 | `RANK() OVER (PARTITION BY org ORDER BY SUM(o.gmv) DESC)` | 名次 | 月 | hq,region,area,supervisor | ✅ |
| 19 | 闭店率 | `期内闭店数 / 期初门店数`（`dim_store.close_date`） | % | 月 | hq,region | ✅ |
| 20 | TopSKU 集中度 | `Top10 SKU 金额 / 总金额` | % | 月 | hq,region | ✅ |
| 21 | 动销率 | `有销量 SKU / 在售 SKU` | % | 周 | — | ⏸ `enabled:false`，缺在售 SKU 快照 |
| 22 | 缺货率 | `缺货 SKU·时长 / 应售 SKU·时长` | % | 周 | — | ⏸ 缺 `snapshot_inventory` 数据 |
| 23 | 库存周转天数 | `平均库存 / 日均销货成本` | 天 | 月 | — | ⏸ 同上 |
| 24 | 人效 | `GMV / 在岗人时` | 元/时 | 月 | — | ⏸ 缺排班数据 |

**停用项的硬要求**：`enabled: false` + `disabled_reason`（写清缺什么），且**不得进 Qdrant**（B3-T7 已实现过滤）。

---

## 4. 每个指标必须带的元数据

```yaml
- name: AOV
  alias: [客单价, 平均客单, 单均价]
  formula: "SUM(f.order_amount)/COUNT(DISTINCT f.order_id)"
  unit: 元
  grain: [day, week, month]
  relevant_columns: [fact_order.order_amount, fact_order.order_id]
  visible_roles: [hq, region, area, supervisor, store, franchisee]
  version: 1
  enabled: true
```

**`relevant_columns` 必须真实存在于第 1 节的字段清单**——这是防幻觉的硬约束，写错字段名会导致召回命中空表。

---

## 5. 构建流程（沿用现有幂等逻辑）

```
读 meta_config_chain.yaml（MetaConfig）
  → truncate meta 四表
  → 写 table_info / column_info / metric_info / column_metric
  → 字段向量化 → Qdrant column collection
  → 指标向量化（**跳过 enabled=false**）→ Qdrant metric collection
  → 维度值全文 → ES
```

`build_meta_knowledge.py` 已支持 `-c` 指定配置，本次不加代码。

---

## 6. 验收

```powershell
cd data-lx-agent
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml

# ① meta 四表
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "
SELECT 'table_info',COUNT(*) FROM meta.table_info UNION ALL
SELECT 'column_info',COUNT(*) FROM meta.column_info UNION ALL
SELECT 'metric_info',COUNT(*) FROM meta.metric_info UNION ALL
SELECT 'metric_enabled',COUNT(*) FROM meta.metric_info WHERE enabled=1 UNION ALL
SELECT 'column_metric',COUNT(*) FROM meta.column_metric;"
# 期望：10 / >60 / 24 / 20 / 20

# ② Qdrant 点数（应 > 0，且与启用指标数一致）
curl -s http://127.0.0.1:6333/collections/<metric_collection>

# ③ ES 文档数
curl -s "http://127.0.0.1:9200/data_agent/_count"

# ④ 幂等：再跑一次，① 的数字不变
```

---

## 7. 冒烟 3 问（链路恢复的证据）

| # | 问句 | 期望命中的表 | 校验方式 |
|---|---|---|---|
| 1 | 华东大区上周销售额多少 | `dw.ads_store_week` 或 `dws_store_day` + `dim_store` + `dim_org` | 与手写 SQL 比 ±0.01 |
| 2 | 长沙门店上个月销售额排名 | `dws_store_day` + `dim_store` + `dim_org` | 排名前 3 与手写一致 |
| 3 | 膨化品类本月占比多少 | `fact_order_line` + `dim_date` | 占比与手写一致 |

**判定**：3 条 SQL 都能执行且数值一致，才算链路恢复；任一条报"表不存在"或数值偏差 > 0.01，打回。

---

## 8. 风险

| 风险 | 对冲 |
|---|---|
| 指标公式引用不存在的字段 | `relevant_columns` 逐条对照第 1 节清单；冒烟验证 |
| 停用指标仍进 Qdrant | 重建后比对"启用数 20"与 Qdrant 点数 |
| 召回命中汇总表以外的表 | 冒烟时打印生成的 SQL，人工看表名 |
| 别名太泛（"店"命中 3 张表） | 别名只写业务叫法，不写泛词 |
