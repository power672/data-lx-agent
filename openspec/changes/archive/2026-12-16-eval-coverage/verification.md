# 验收结论：eval-coverage

| 项 | 内容 |
|---|---|
| 状态 | **在途**（G1/G2 部分完成，G3–G6 见 tasks.md） |
| 最近更新 | 2026-12-16 |
| 范围 | 评测覆盖补全：周环比、指标覆盖、明细/多轮/其它 |
| 基线 | 29 条用例，`28/28 + known_fail 1/1`，门禁 PASS；**但 C26 为 flaky（4/5），2.6 未勾** |

## 一、已落地的用例

| tasks | case | 指标 | 期望值 | 3 轮 |
|---|---|---|---|---|
| 1.1 | C19 | wow 周环比 | -10.44 | 3/3 |
| 2.1 | C20 | attach_rate | 8.4912 | 3/3 |
| 2.2 | C22 | channel_share | 线下 73.99 / 线上 26.01 | 3/3 |
| 2.3 | C24 | customer_count | 5000 | 3/3 |
| 2.4 | C23 | discount_rate | 9.67 | 3/3 |
| 2.5 | C25 | member_penetration | 62.01 | 3/3 |
| 2.6 | C26 | sales_per_sqm | 107.6926 | **4/5 flaky** |
| 2.7 | C27 | store_daily_avg_gmv | 14555.74 | 3/3 |
| 2.8 | C28 | store_month_rank | 上海 11 店名次 | 3/3 |
| 2.10 | C30 | topsku_concentration | 2.4121 | 3/3 |
| 2.11 | C21 | total_orders | 885976 | 3/3 |

## 二、C26 的修复记录（口径已修对，但仍 flaky）

**当前状态**：单跑 3/3、全量 2/3、补跑 5 轮 **3/5**、补完类型标注后 5 轮 **4/5**，是 flaky，**tasks 2.6 未勾**。

**五次迭代，失败点逐步收敛：**

| # | formula / description | 结果 | 失败原因 |
|---|---|---|---|
| 1 | `SUM(gmv)/SUM(area_sqm)/COUNT(DISTINCT date_id)` | 4.8951（错 22 倍） | `SUM(area)` 在店日表已含 22 天，重复除 |
| 2 | `SUM(gmv)/SUM(area_sqm)` | 店日 107.69 对 / 店月 2369.24 错 | 跨粒度不一致；C26 **0/5**，模型按 30 天摊得 78.97 |
| 3 | `.../COUNT(DISTINCT date_id)/(SELECT SUM(area_sqm) FROM dim_store)` | 跨粒度一致（均 107.6926） | 但 C26 **0/3**：结构对了，天数仍取 `DAY(LAST_DAY(...))`=30 |
| 4 | 同上 + description 写入「不得用自然月天数，当前 22 天」 | 单跑 3/3、全量 2/3、补跑 **3/5** | 禁令生效；暴露日期类型缺陷 |
| 5 | 7 处时间字段补 `yyyyMMdd` 整数 / `'YYYY-MM'` 字符串类型标注 | **4/5** | 标注未生效；通过率靠月表命中比例上升 |

**第 3 → 第 4 步证明了 description 的作用：**

第 3 步 formula 完全正确、跨粒度验证也过了，但 C26 仍 0/3。
三轮 SQL 结构都对（分母 = 天数 × 子查询总面积），分歧只在天数取 30 还是 22：

```
r0  SUM(asm.gmv) / DAY(LAST_DAY(CONCAT('2026-11','-01'))) / (SELECT SUM(area_sqm) FROM dim_store)
r1  SUM(m.gmv)   / DAY(LAST_DAY('2026-11-01'))           / (SELECT SUM(area_sqm) FROM dim_store)
r2  SUM(a.gmv)   / 30                                    / (SELECT SUM(d.area_sqm) FROM dim_store)
```

**formula 只约束「结构」，不约束「语义」。** `COUNT(DISTINCT date_id)` 写在公式里，
模型能照抄；但「为什么用有数据的天数而不是自然月天数」这个业务理由，
公式表达不了，必须写进 description。

第 4 步把理由写进去后，模型再没写过 `DAY(LAST_DAY(...))`，
改用 `/22` 或 `COUNT(DISTINCT date_id)`。**口径问题到此解决。**

**但补跑 5 轮仍是 3/5，根因与「天数」无关：**

| 轮 | 底表 | 天数写法 | 日期条件 | 结果 |
|---|---|---|---|---|
| r0 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.69 |
| r1 | `dws_store_day` | `COUNT(DISTINCT date_id)` | `date_id >= '2026-11-01'` | ❌ NULL |
| r2 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
| r3 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.69 |
| r4 | `dws_store_day` | `COUNT(DISTINCT date_id)` | `date_id >= '2026-11-01'` | ❌ NULL |

**走月表 + 写死 `/22` 的三轮全对；走店日表 + 字符串日期字面量的两轮全错。**

根因：`dws_store_day.date_id` 是 `int`，与 `'2026-11-01'` 比较时 MySQL 把
字符串转成整数 `2026`，`date_id >= 2026 AND date_id < 2026` 恒假 → 空集 → NULL。

实测确认：

```
date_id >= '2026-11-01' AND date_id < '2026-12-01'  →  0 行
date_id BETWEEN 20261101 AND 20261130               →  2200 行
CAST('2026-11-01' AS UNSIGNED)                      →  2026
```

**这是日期类型缺陷，不是口径问题，也不是提示词遵循问题。**
与 C06 的 `COALESCE` 也无关。已记入 roadmap/11。

**待修方向**：在元数据里把 `date_id` 标成 `yyyyMMdd` 整数（现在
`dws_store_day.date_id` 的 description 只写「日期，关联 dim_date.date_id」，
`dim_date.date_id` 才写了「yyyyMMdd 整数」），让生成侧知道不能写日期字符串。修完复跑 C26。

### 2.1 第 5 步：类型标注补完后仍未修好（4/5）

7 处 `date_id` / `month_key` / `week_key` 的 description 全部改写为含类型说明，
重建知识库后确认落库：

```
column_info=72 / column 72 向量 / metric_info=24 / column_metric=45 / metric 17 向量
dws_store_day    date_id    INTEGER     日期，yyyyMMdd 整数（如 20261101）…
ads_store_month  month_key  VARCHAR(7)  月键，'YYYY-MM' 字符串（如 2026-11）…
dim_date         week_key   VARCHAR(8)  ISO 周键，如 2026-W49…
```

复跑 `--runs 5 --only C26`：

| 轮 | 底表 | 天数写法 | 日期条件 | 结果 |
|---|---|---|---|---|
| r0 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
| r1 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
| r2 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
| r3 | `dws_store_day` | `COUNT(DISTINCT date_id)` | `date_id >= '2026-11-01'` | ❌ NULL |
| r4 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |

r3 的 SQL：

```sql
SELECT SUM(dws_store_day.gmv) / COUNT(DISTINCT dws_store_day.date_id)
       / (SELECT SUM(dim_store.area_sqm) FROM dim_store) AS sales_per_sqm
FROM dws_store_day
WHERE dws_store_day.date_id >= '2026-11-01'
  AND dws_store_day.date_id < '2026-12-01'
```

**这 4 次通过全都走月表，`month_key='2026-11'` 本来就是字符串，完全绕开了 `date_id`。**
分母是写死的 `/22`，不是 `COUNT(DISTINCT date_id)`。
所以 **4/5 不能算标注生效**——改完标注后，唯一真正碰到 `date_id` 的那一轮，写的还是日期字符串。

**两个 5 轮的样本构成不同，这是最该记的一点：**

| | 月表轮次 | 店日表轮次 | 通过率 |
|---|---|---|---|
| 补标注前 | 3 | 2 | 3/5 |
| 补标注后 | 4 | 1 | 4/5 |

店日表命中一次错一次（2/2、1/1 全错）。通过率从 60% 涨到 80%，
**全部来自「走月表的比例上升」，不是修复效果**。`--runs 5` 这种小样本判「修好了」
会被构成漂移骗过去——这是评测方法本身的坑，比 C26 这个用例更重要。

**标注为什么没生效（已排除 DB 未更新）：**

`merge_retrieved_info` → `filter_table` → `generate_sql` 链路上，`generate_sql` 拿到的
`table_infos` 是整表 `yaml.dump`，字段的 `type` 与 `description` 都在里面，确实进了 prompt。
问题在于：**「不要写日期字符串」是否定式约束，而 prompt 里没有对应的正向模板。**

`add_extra_context._time_section` 本应提供这个正向模板：

```python
if keys:
    hint = f"统计请用 dim_date 的对应键（{' / '.join(keys)}），不要用 date_id 区间近似。"
else:
    hint = f"统计请用 date_id BETWEEN {time_range['start']} AND {time_range['end']}（闭区间）。"
```

但它只在 `resolve_time` 命中时执行，而 `resolve_time` 的 `TIME_WORDS` 只有 11 个
**相对**时间词（本月 / 上月 / 今年…），`2026 年 11 月` 这类**绝对**时间永远不命中 →
`time_range` 为空 → `_time_section` 整段不出现 → **模型拿不到 `date_id BETWEEN 20261101 AND 20261130`
这个正确写法，只能自己编**。

日志可证：每一轮都是 `未识别时间范围：query=2026 年 11 月的坪效是多少`。

**结论：这不是「description 写得不够」的问题，是「正向模板缺席」的问题。
继续加 description 不会好转。** 修法二选一：

1. `resolve_time` 扩绝对时间解析（`2026 年 11 月` → `2026-11`），命中后 `_time_section` 自然给出 `BETWEEN`
2. `add_extra_context` 在 `time_range` 为空时也从 `as_of` 兜底给出当日/当月写法

两者都是生成链路改动，**不在本变更（eval-coverage）范围内**，已记入 roadmap/11。

## 三、已知缺陷（不在本变更范围内，已记入 roadmap/11）

> 本节是**过程中逐步发现**的记录（按时间顺序，含当时的原始证据）；
> 完整清单与归属变更见第五节汇总表。

| 缺陷 | 证据 | 归属 |
|---|---|---|
| `fanout_guard` 不检查「不可加度量跨粒度累加」 | `target_achievement` 的 `dws_store_day JOIN fact_target`：右表唯一键被完整覆盖 → 放行，但 `SUM(target_gmv)` 被累加 22 次（95.31% → 4.33%） | 守卫本身，建议单开工 |
| 查无实体时 `COALESCE(SUM(x), 0)` 把「无数据」变「0」 | C06 五轮挂一轮（4/5）：r4 生成 `COALESCE(SUM(gmv), 0)`，子查询 `store_name='火星一号店'` 正确查无此店，外层兜零 | 生成侧 prompt |
| 绝对时间不注入正向日期写法 | C26 五轮均为 `未识别时间范围`（`TIME_WORDS` 无绝对时间词），`_time_section` 整段缺席 → 模型自编 `date_id >= '2026-11-01'` | `resolve_time` / `add_extra_context` |
| 小样本评测被构成漂移骗过 | C26 补标注前 3 月表+2 店日表=3/5，补标注后 4 月表+1 店日表=4/5，通过率涨了但缺陷一次没修 | 评测方法论（`--runs` 只看分子） |

## 四、待办

- tasks 2.6：等生成链路补上绝对时间的 `date_id BETWEEN` 正向模板后复跑（不是继续加 description）
- tasks 2.9（`target_achievement`）：等 `fanout_guard` 盲区修复或改用子查询先聚合
- G3 / G4 / G5 / G6 见 tasks.md

## 五、本变更照出的系统缺陷（超出评测集范围）

| # | 缺陷 | 后果 | 归属变更 |
|---|---|---|---|
| 1 | `yoy` / `sssg` / `closure_rate` 声明了不存在的能力 | 召回后得 NULL | 已在本变更修复（G7 停用） |
| 2 | `customer_count` 的 formula 与描述差 100 倍 | 无法判断用哪个 | 已在本变更修复 |
| 3 | `sales_per_sqm` 的 formula 依赖底表粒度 | 换表错 22 倍 | 已在本变更修复 |
| 4 | `date_id` 类型标注缺失 + 绝对时间不解析 | 日期字符串 → 条件恒假 → 0 行 | `absolute-time-parse` |
| 5 | `target_gmv` 不可加却被跨粒度 SUM | 达成率 4.33% vs 95.31% | `non-additive-guard` |
| 6 | 查无实体时 `COALESCE(SUM(x),0)` 把空变 0 | 用户以为"卖了 0 元" | 归入 `absolute-time-parse` 一并看（生成侧） |

**结论：评测集扩容的第一阶段已达成目的——它不是一个"补测试"的变更，
而是一次元数据与生成链路的审计。**

## 六、方法学发现：构成漂移

C26 的通过率从 3/5 升到 4/5，但**没有任何一轮缺陷被修复**——
升的是"走月表（不触发缺陷）"的轮次占比。

| | 月表轮次（不触发缺陷） | 店日表轮次（触发缺陷） | 总通过率 |
|---|---|---|---|
| 补标注前 | 3 | 2 | 3/5 |
| 补标注后 | 4 | 1 | 4/5 |

店日表命中一次错一次（2/2 → 1/1，始终全错）。分子从 3 涨到 4，
**全部来自分母里"不触发缺陷"那一类的占比上升，缺陷本身一轮都没修。**

**小样本下，路径构成变化会伪装成改善。**
后续所有"修复前后对比"必须固定路径或分层统计，不能只看总通过率。

## 七、附：覆盖矩阵快照（收口时定稿）

> 本文替代 `EVAL-COVERAGE-TAIL.md` 第三节。原文件已按 tasks 8.6 删除，
> **矩阵是那份文档唯一不可替代的内容**，故完整搬到这里作为永久快照。

### 7.1 能力 × 用例矩阵（终态，29 条）

| 能力 | 具体形态 | 现有用例 | 覆盖 |
|---|---|---|---|
| **组织解析** | 全国 | C04 / C14 / C16 | ✅ |
| | 大区 | C09 | ✅ |
| | 省 | C11 | ✅ |
| | 市 | C01 / C12 | ✅ |
| | 单店 | C03 | ✅ |
| | 不存在门店 | C06 | ✅ |
| **时间解析** | 指定月 | 多数 | ✅ |
| | 上周 | C10 | ✅ |
| | 今年 | C13 | ✅ |
| | 今天 / 昨天 / 本月 / 上季度 | — | → eval-coverage-2（G5） |
| **指标** | 销售额 GMV | 9 条 | ✅ |
| | 客单价 AOV | C05 | ✅ |
| | 品类占比 | C02 | ✅ |
| | 排名 | C01 / C08 / C28 | ✅ |
| | 周环比 wow | C19 | ✅ |
| | 同比 yoy / 同店增长 sssg | — | ⛔ 已停用（缺 2025 年数据，见 G7） |
| | YTD 累计 | C13 | ⏭ 与 C13 等价，无新考点 |
| | 连带率 / 订单量 / 渠道占比 / 折扣率 | C20 / C21 / C22 / C23 | ✅ |
| | 月活会员数 / 会员渗透率 | C24 / C25 | ✅ |
| | 单店日均 GMV / 坪效 | C27 / C26 | ✅ |
| | TopSKU 集中度 | C30 | ✅ |
| | 达成率 target_achievement | — | ⏸ 待守卫（`non-additive-guard`） |
| **查询形态** | 聚合 | 多数 | ✅ |
| | 排序 + LIMIT | C01 / C08 / C28 | ✅ |
| | 明细（无聚合） | — | → eval-coverage-2（G3） |
| **多轮** | 追问 / 指代 | — | → eval-coverage-2（G4） |
| **拒答** | 写意图 | C07 | ✅ |
| | 越权 | C15 / C17 / C18 | ✅ |
| | 指标级 | C17 | ✅ |
| | 列级 | C18 | ✅ |
| | 空结果 | C06 | ✅ |
| | 语义歧义 | — | → eval-coverage-2（G6） |

### 7.2 六个空格的逐格结论

| 能力 | 结论 |
|---|---|
| 同环比 → wow | ✅ C19 |
| 同环比 → yoy / sssg | ⛔ 数据不支持（无 2025 数据，指标已停用） |
| 同环比 → ytd | ⏭ 跳过（与 C13 等价，无新考点） |
| 指标覆盖 | ✅ 15/17 已覆盖（剩余 2 个：target_achievement 待守卫、sales_per_sqm 待口径） |
| 明细查询 | → eval-coverage-2 |
| 多轮追问 | → eval-coverage-2 |
| 时间词扩展 | → eval-coverage-2 |
| 语义歧义 | → eval-coverage-2 |

**能填的已填，数据不支持的已标注，剩余 4 个空格显式移出。**

### 7.3 18 → 29 的净增（不是 42）

原设计规划 6 组 42 条，实际落地 11 条（G1 的 wow 1 条 + G2 的 10 条）：

| 组 | 规划 | 实际 | 差额原因 |
|---|---|---|---|
| G1 同环比 | 4 | 1（C19） | yoy / sssg 数据不支持；ytd 与 C13 等价；环比因 11 月 22 天 / 12 月 8 天不是真月环比 |
| G2 指标覆盖 | 11 | 10（C20–C25、C26–C28、C30） | 2.6 / 2.9 未过门槛，移到 eval-coverage-2 |
| G3 明细查询 | 4 | 0 | 整组移到 eval-coverage-2 |
| G4 多轮追问 | 3 | 0 | 整组移到 eval-coverage-2 |
| G5 时间词扩展 | 3 | 0 | 整组移到 eval-coverage-2 |
| G6 歧义与拒答 | 2 | 0 | 整组移到 eval-coverage-2 |
| **合计** | **27** | **11** | |

（18 + 11 = 29，与当前基线一致。G7 的 3 个停用指标是配置项不是用例，不占条数。）
