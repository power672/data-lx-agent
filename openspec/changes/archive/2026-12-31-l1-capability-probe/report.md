# 能力探测报告：`eval/cases_explore.yaml`（15 条 · L1 数据 · 2026-12-31）

> **这不是护栏**。`eval/cases_explore.yaml` 不进 `cases_chain.yaml`（42 条）、
> 不进 GATE（`--limit 99` → `[GATE] SKIP (subset)`，exit 0）、不进 pass@k 分母。
> 本报告只回答「L1 数据进来之后，能力到哪、卡在哪」。
> `as_of` 统一 `2026-12-09`（L1 数据 2026-09-10 ~ 12-08）；评测数据版本
> `data_version=0f9a8b5b1f1f…e010`（`data_profile=L1`）。

## 一、跑法与结果总览

> ⚠️ **`--runs 3` 这一轮被 LLM 端点故障污染，不作能力数字。**
> r2 **15/15 `Connection error.`**（LLM 端点故障），r1 多条 `Request timed out.` / `Connection error.`
> → `eval/results/20261231-135927.json` 顶层的 `passed / pass_at_k / pass_caret_k / flaky_count`
> **一律不引用**（本报告与 roadmap/11 都不写「6/15」「flaky 6」这类数字）。
> 只用 **r0 / r1 的有效观察**，并逐条标出哪一轮是环境故障。

| 轮次 | 命令 | 结果 JSON | 数字 |
|---|---|---|---|
| 冒烟 `--runs 1` | `run_eval.py --file eval/cases_explore.yaml --limit 99 --runs 1` | `eval/results/20261231-133415.json` | total 15 / passed **11** / 4 FAIL（P04、P04b、P09、P11）——单轮，作次轮观察 |
| 正式 `--runs 3` | 同上 `--runs 3` | `eval/results/20261231-135927.json` | ⚠️ **该轮无效（端点故障）**，`passed 6 / pass_at_k 6/15 / pass_caret_k 0/14 / flaky 6 / untested_partial ['P13']` 仅作过程记录，**不作能力结论** |

**逐轮分开看**：

| 轮 | 通过（PASS） | 降级 / 环境故障 | 是否可用 |
|---|---|---|---|
| **r0** | 9：P01 P02 P03 P05 P06 P07 P08 P12 P14 | 1 DEGRADED：P13（值对但 `filter_table_timeout` 不计）；5 FAIL：P04 P04b P09 P10 P11 | ✅ 有效 |
| **r1** | 8：P01 P02 P03 P04 P05 P06 P07 P10 | 7 FAIL：P04b P08 P09 P11 P12 P13 P14（其中 **P08 `Request timed out.`、P12/P13/P14 `Connection error.` 属环境**，不是能力） | ✅ 有效（扣掉环境 4 条后，有效判定 11 条） |
| **r2** | 0 | **15 FAIL 全部 `Connection error.`** | ❌ **无效**（LLM 端点故障） |

> 有效轮（r0 ∪ r1）里至少过过一次的共 **11 条**：P01 P02 P03 P04 P05 P06 P07 P08 P10 P12 P14；
> P13 值对但 r0 降级（不计）→ ◐；**稳定失败（r0/r1 均错）3 条：P04b、P09、P11**。
> 通过数口径：r0 的 9 PASS 中 P04/P10 不在，r1 的 8 PASS 里 P04/P10 补上——按「有效轮至少过一次」为 11 条。

## 二、15 条探测结果表（按有效轮 r0 / r1 判，r2 无效）

`round_marks` 仍按 r0 / r1 / r2 顺序（T = 本轮判过，F = 未过）；
**`判定` 只看有效轮 r0 / r1**（r2 全 `Connection error.` → 无效）；
`归因` 取 口径 / 选表 / 时间 / 规模 / 指代 / 环境。

| id | 问句 | round_marks | 判定（r0/r1 有效轮） | 归因 | 说明 |
|---|---|---|---|---|---|
| P01 | 2026 年 11 月销售额比 10 月涨了百分之多少 | T,T,F | ✅ 有效轮 2/2 | — | 3.49；r2 无效（`Connection error.`）。SQL 走 `ads_store_month`（r1）/ `dws_store_day`（r0）均对 |
| P02 | 2026 年 10 月 1 日到 12 月 8 日全国销售额是多少 | T,T,F | ✅ 有效轮 2/2 | — | 273837802.54；r2 无效 |
| P03 | 国庆（10/1–3）日均比 9 月日均高百分之多少 | T,T,F | ✅ 有效轮 2/2 | — | 47.50；r2 无效 |
| P04 | 2026 年 11 月促销日日均比非促销日高多少元 | F,T,F | ❌ 有效轮 1/2（写法随机） | **口径** | r0 实际 `10586.52`（期望 `3017158.27`）：日均写成 `SUM(gmv)/COUNT(DISTINCT store_id)/COUNT(DISTINCT date_id)`，**多除一次门店数**。r1 写对（`SUM(CASE)/COUNT(DISTINCT date_id)`）→ 写法随机。r2 无效 |
| P04b | 11 月**会员日**当天比当月非促销日日均高多少元 | F,F,F | ❌ 有效轮 0/2 | **口径 + 题意** | r0 `9978998.56`（把全部促销日当会员日，且除乘优先级错）；r1 `3017158.27`（仍是促销日语义）。`dim_date.is_promotion` 的 alias 只有 `[促销, 促销日, 是否促销]`，**没有「会员日」**；「会员日」只出现在造数脚本注释 → 模型无法把 11-08 认成会员日。r2 无效 |
| P05 | 11/2–11/22 连续三周每周都在下滑的门店有多少家 | T,T,F | ✅ 有效轮 2/2 | — | 216；r0 用 `date_id` 分三段（11-02~08 / 09~15 / 16~22）算对 |
| P06 | 11 月销售额最高的那一周卖了多少钱 | T,T,F | ✅ 有效轮 2/2 | — | W45 30839024.00 |
| P07 | 11 月四个完整自然周，每周销售额从高到低 | T,T,F | ✅ 有效轮 2/2 | — | W45 30839024.00 / W46 30077886.41 / W47 27659498.57 / W48 27643998.30；r0 用 `HAVING COUNT(DISTINCT date_id)=7` 筛完整周（对） |
| P08 | 11 月华东大区销售额前 5 的城市 | T,F,F | ◐ r0 答对，r1 环境超时 | 环境（r1） | r0 答对（上海 14874489.30 …宁波 3748685.46）；r1 `Request timed out.`、r2 无效 → **能力上可答**，失败是环境 |
| P09 | 11 月全国五大区销售额从高到低排名 | F,F,F | ❌ 有效轮 0/2（**稳定失败**） | **口径（层级）** | r0、r1 均写 `o.org_type = '大区'` → 过滤全空（冒烟那轮写的是 `o.level = 2`，同样空）。门店 `org_id` 挂 **level=4 城市节点**，大区名是 `华东/华南/华中/西南/华北`（无「大区」后缀）→ 两种写法都过滤不出行。正解 `o.path LIKE '/HQ/R01/%'` 或 CASE 前缀。根因指向 `dimension.yaml` 的 level=2 声明与实物不符（见 §六） |
| P10 | 11 月华东大区卖得最好的三个品类 | F,T,F | ❌ 有效轮 1/2 | **规模** | r0 3024（104.3s，`fact_order_line` 明细月度聚合）；r1 同 SQL 过了（膨化 8738613.27 / 饮料 7630542.09 / 糖巧 7519284.42）。gold 走 `dws_store_cate_day`（0.1~0.3s）但 **KB 不含此表** → 模型只能走明细，随并发是否撞 60s 超时 |
| P11 | 11 月比 10 月增长最多的三个品类 | F,F,F | ❌ 有效轮 0/2（**稳定失败**） | **规模** | r0/r1 均 3024：`fact_order_line` 两月对比聚合 >60s（r1 SQL `WHERE d.month_key IN ('2026-10','2026-11')`）。gold 走 `dws_store_cate_day`（KB 外） |
| P12 | 11 月线上渠道销售额占比多少 | T,F,F | ✅ r0 通过（r1 环境错） | 环境（r1） | r0 26.027 ✅（`fact_order ⋈ dim_channel`，`channel_type='线上'`）；r1 `Connection error.`、r2 无效 |
| P13 | 11 月加盟店销售额占比多少 | T,F,F | ◐ r0 值对但降级；r1 环境错 | 环境 + 降级 | r0 值 88.70 对但 `round_degraded=['filter_table_timeout']`（模型上游 60s 降级）→ 该轮 marks=True 但不计 n_pass；r1 `Connection error.`、r2 无效。**有效轮无可计判定**（`untested_partial=['P13']`） |
| P14 | 12/1–12/8 日均比 11 月日均低百分之多少 | T,F,F | ✅ r0 通过（r1 环境错） | 环境（r1） | r0 11.70 ✅；r1 `Connection error.`、r2 无效 |

**小结（只算有效轮 r0 / r1）**：

- **有效轮内答对**（11 条）：P01 P02 P03 P05 P06 P07（6 条 2/2）+ P08 P12 P14（r0 对、r1 环境错）+ P04 P10（各 1/2，写法/规模随机）+ P13（r0 值对但降级 ◐）；
- **有效轮内 0/2 稳定失败**：**P09（层级口径）、P11（规模 3024）、P04b（会员日无 alias）**；
- **有效轮 1/2 随机**：P04（口径）、P10（规模）；
- **环境故障（不计能力）**：r2 全 15 条；r1 的 P08 / P12 / P13 / P14（4 条）。


## 三、M3 选表比对（SQL 里的 `FROM/JOIN` 表 vs gold 用的表）

口径：从每轮 `validate_sql` 的 SQL 里抽 `FROM`/`JOIN` 后的表名（去掉 CTE 名），
与 `cases_explore.yaml` 里 `gold_sql` 的表名比对。

| id | gold 用的表 | 模型选过的表（按轮） | 判定 |
|---|---|---|---|
| P01 | `ads_store_month` | r0 `dws_store_day` / r1 `ads_store_month` | 等价（后者=gold） |
| P02 | `ads_store_month` | r0 `dws_store_day` / r1 `fact_order` | 等价（明细更慢但正确） |
| P03 | `dws_store_day` | r0/r1 `dws_store_day` | =gold |
| P04 | `dws_store_day` + `dim_date` | r0/r1 同 | =gold |
| P04b | `dws_store_day` | r0/r1 `dws_store_day` + `dim_date` | 表对、口径错 |
| P05 | `dws_store_day` + `dim_date` | r0 同 / r1 `dws_store_day` | =gold |
| P06 | `dws_store_day` + `dim_date` | r0 `dws_store_day`+`dim_date` / r1 `fact_order`+`dim_date` | 等价 |
| P07 | `dws_store_day` + `dim_date` | r0 `fact_order`+`dim_date` / r1 `dws_store_day`+`dim_date` | 等价 |
| P08 | `dws_store_day` + `dim_store` + `dim_org` | r0 `fact_order`+`dim_store`+`dim_org`+`dim_date` | 等价（明细，r0 3.5s 内） |
| P09 | `dws_store_day` + `dim_store` + `dim_org` | r0 `ads_store_month`+`dim_store`+`dim_org` / r1 `fact_order`+`…` | **表对、层级过滤错**（`o.org_type='大区'` / `o.level=2`） |
| P10 | `dws_store_cate_day` + `dim_store` + `dim_org` | r0/r1 `fact_order_line`+`dim_store`+`dim_org`+`dim_date` | **表选不到 gold 那层**：`dws_store_cate_day` 不在 KB → 只能明细 → 3024 |
| P11 | `dws_store_cate_day` | r0/r1 `fact_order_line`+`dim_date` | 同上：**KB 缺口** + 3024 |
| P12 | `fact_order` + `dim_channel` | r0 同 | =gold |
| P13 | `dws_store_day` + `dim_store` | r0 `ads_store_month`+`dim_store` | 等价 |
| P14 | `dws_store_day` | r0 `dws_store_day`+`dim_date` | =gold |

**结论**：**没有「稳定选错表」（选到不相干的表）的用例**（15 条，有效轮 r0/r1）→
**M3 的「≥2 条稳定选错表」触发条件未满足**。模型选表的守规度很好：
口径上需要的表它都选到了，缺口在两处结构性问题——
1. **KB 不含 `dws_store_cate_day`**（品类 × 区域 / 品类环比要走它才快）→ 模型只能落到
   `fact_order_line` 明细，月度聚合撞 60s `max_execution_time`（P11 r0/r1 均 3024、P10 r0 3024；M5-2/M5-5 同样）；
2. **组织层级口径**：门店 `org_id` 挂 level=4 城市节点，`o.level=2` / `o.org_type='大区'`
   过滤全空（P09 r0/r1 均空、M5-3 同样），正解是 `o.path LIKE '/HQ/R0x/%'` 或 CASE WHEN 前缀；
   根因在 `dimension.yaml` 的大区/省区声明与实物不符（见 §六）。

## 四、M3 多轮（真实服务 smoke：`main.py` + `mint_token --persona hq_admin` + `smoke_query.py` 同 thread 两次）

服务 `GET /health` → `{"status":"ok"}`；token 24h 有效；全程 SSE 真实链路（走 chat 库历史）。

| 用例 | 轮次 | 问句 | SQL 要点 | 结果 | 判定 |
|---|---|---|---|---|---|
| **T1** `mt-t1` | Q1 | 2026 年 11 月华东大区销售额多少 | `ads_store_month ⋈ dim_store ⋈ dim_org`，`o.path LIKE '/HQ/R01/%'` | `47823054.10` | 基线参考 |
| | Q2 | **那华南呢** | `dws_store_day ⋈ dim_store ⋈ dim_org`，`date_id BETWEEN 20261101 AND 20261130`，`o.path LIKE '/HQ/R02/%'` | `29310662.30` | **✅ 答对**（华南 = 29310662.30，与 gold 一致；时间窗继承 11 月、区域换成华南） |
| **T2** `mt-t2` | Q1 | 2026 年 11 月各大区销售额从高到低排名 | `fact_order ⋈ dim_store ⋈ dim_org`，`o.org_type = '大区'` | `[]` | 首问失败（同 P09 层级口径） |
| | Q2 | **华东和华南差多少** | `fact_order ⋈ dim_store ⋈ dim_org ⋈ dim_date`，`month_key='2026-11'`，`CASE WHEN o.path LIKE '/HQ/R01/%' …` / R02 | 华东 47823054.10 / 华南 29310662.30 / 差额 **18512391.80** | **✅ 接续答对**（继承 11 月时间窗；区域换成华东/华南两列并算差） |
| **T3** `mt-t3` | Q1 | 2026 年 11 月膨化品类卖了多少钱 | `fact_order_line ⋈ dim_date`，`category_l1='膨化'`，`month_key='2026-11'` | 3024（74.3s） | 规模失败（同 P10/P11） |
| | Q2 | **饮料呢** | 同构，`category_l1='饮料'`，时间窗仍 `2026-11` | 3024（83.2s） | 指代/切换**正确**（品类换成饮料、保留 11 月），失败仅因明细月度聚合超时 |

**观察点**（日志）：
- 接续问 `resolve_time` 输出「未识别时间范围：query=那华南呢」→ 时间窗靠 chat_history 传递；
- `extract_keywords` 对「那华南呢」抽到 `['华南', '那华南呢']`；
- `recall_metric` 接续问召回 `['target_achievement']`（首问为 `['GMV']`）→ **召回仍按原句**（R23 现状）：
  **R23「多轮 Query 改写」的隐患已实测存在**；
- `generate_sql` 靠 chat_history 把指代补全成正确 SQL → **T1/T2 答对**（chat_history 兜住），
  说明「R23 未做」的代价目前只在召回层。

**结论**：**M3 多轮（指代承接）T1 / T2 实测答对（chat_history 兜）；T3 的指代与时间窗切换也对，是明细超时拖累。
R23 的隐患（召回按原句：`recall_metric` 接续召回 `target_achievement` 而非 `GMV`）已实测，但未导致答错。**

## 五、M5 五条多维交叉（真实服务 smoke，各跑一次，同一 token）

| # | 问句 | 模型 SQL 走法 | 结果 | 耗时 | 判定 |
|---|---|---|---|---|---|
| M5-1 | 2026 年 11 月上海各品类销售额前 5 | `fact_order_line ⋈ dim_store ⋈ dim_org ⋈ dim_date`，`o.path LIKE '/HQ/R01/R01-P01/%'` | 5 行：膨化 2714052.23 / 饮料 2373450.65 / 糖巧 2333013.12 / 坚果 2071386.36 / 辣条 1604562.76 | 72.0s | **✅ 正确**（模型没被引导到 `dws_store_cate_day`，但单城市明细聚合勉强过 60s） |
| M5-2 | 2026 年 11 月各渠道各品类销售额前 5 | `fact_order_line ⋈ fact_order ⋈ dim_date ⋈ dim_channel`（WITH 排名） | **3024** | 135.3s（含 `filter_table_timeout` 降级） | ❌ 明细 × 渠道 × 品类月度聚合必超时（实测 gold 走同路线 185.9s） |
| M5-3 | 2026 年 11 月各大区各品类销售额 | `fact_order_line ⋈ dim_store ⋈ dim_org`，**`AND o.level = 2`** | `[]`（空） | 57.6s | ❌ 层级口径错（同 P09） |
| M5-4 | 2026 年 11 月华东大区比 10 月涨了百分之多少 | `dws_store_day ⋈ dim_date ⋈ dim_store ⋈ dim_org`，`o.path LIKE '/HQ/R01/%'` | `3.59` | 19.1s | **✅ 正确**（华东 10 月 46166113.86 → 11 月 47823054.10，+3.59%） |
| M5-5 | 2026 年 11 月哪些品类销售额比 10 月下滑 | `fact_order_line ⋈ dim_date`，两月 `CASE WHEN` | **3024**（且 gold 实查 **0 行**：9 品类两月全部上涨） | 94.5s | ❌ 规模超时；**问法本身业务上无解**（数据全涨，需换「增长最少的品类」类问法） |

**结论**：M5 五条里 **1 条正确（M5-1）、1 条正确且快（M5-4 19.1s）、3 条失败**
（2 条 3024 = 明细月度聚合；1 条空 = 层级口径）。与大表实测一致：
`dws_store_cate_day` 路线 0.1~0.3s、`fact_order_line` 路线整月 185.9s 必超 60s 门。

## 六、归因汇总（口径 / 选表 / 时间 / 规模 / 指代）

| 归因类 | 受影响的用例（有效轮 r0/r1） | 根因 | 是否能力缺陷 |
|---|---|---|---|
| **口径** | P04（r0 错 / r1 对）、P04b（r0/r1 均错）、P09（r0/r1 均空）、M5-3 | ① 日均分母写成 `COUNT(DISTINCT store_id)*COUNT(DISTINCT date_id)`（多除门店数）；② 「会员日」无元数据（`is_promotion` alias 只有 `[促销, 促销日, 是否促销]`）；③ 大区层级用 `level=2`/`org_type='大区'` 过滤挂 level=4 的门店 → `dimension.yaml` 的 level=2 声明与实物不符 | 是（P04/P04b 为提示词口径不稳定；**P09 归 `dimension.yaml` 声明与实物不符 → 旧待升级项触发**） |
| **选表** | 无稳定选错表（15 条选表与 gold 等价或同层，见 §三） | **M3「≥2 条稳定选错表」触发条件未满足** | 否；问题在 KB 缺口（`dws_store_cate_day` 不在 KB） |
| **规模** | P10（r0 3024 / r1 过）、P11（r0/r1 均 3024）、M5-2、M5-5 | `fact_order_line` 明细月度聚合 60s 语句超时（`max_execution_time=60000`，错误 3024）；`dws_store_cate_day` 实测 0.1~0.3s 但 **KB 无此表** | 是 → **M5 触发**（R38/R40 未做的直接后果） |
| **时间** | 无 | 15 条里 `resolve_time` 全部识别正确（含「国庆假期」「会员日」「12 月 1 日到 8 日」） | 否 |
| **指代** | 无（T1/T2/T3 接续均正确切换品类/区域并继承时间窗） | 召回按原句（R23 未做）：`recall_metric` 接续召回 `['target_achievement']`（首问 `['GMV']`）；生成靠 chat_history 兜住 | 否（**R23 隐患实测存在**，当前答对是 chat_history 兜的） |
| **环境** | r2 15/15 全 `Connection error.`；r1 的 P08 `Request timed out.` / P12 / P13 / P14 `Connection error.` | LLM 端点 `Connection error.` / `Request timed out.` | 否（不是产品能力/性能）→ **`--runs 3` 整轮无效，不作能力数字** |

## 七、局限与未做

- **`--runs 3` 整轮无效**：r2 15/15 `Connection error.`（LLM 端点故障）、r1 多条 `Request timed out.` / `Connection error.` →
  `eval/results/20261231-135927.json` 的 `passed 6 / pass_at_k 6/15 / pass_caret_k 0/14 / flaky 6`
  **不作能力数字**（只当过程记录）；结论只用 r0/r1 的有效观察；
- P13 的 r0 被 `filter_table_timeout` 降级（值 88.70 对但不计）→ 有效轮内无可计判定
  （`untested_partial=['P13']`）；
- M5-5 问句设计有缺陷（两月 9 品类全涨，gold 空）；「会员日」为数据侧缺词；
- 本探测**不进护栏**，不新增任何 `specs/` 基线需求、不改 `spec_verifiers.yaml` 三态（55/23/0/78）；
- **触发的旧待升级项**（roadmap/11）：
  - 「`dimension.yaml` 的大区/省区声明与物理结构不符」→ **触发条件成立**
    （「模型按【可切维度】段生成的大区 SQL 返回空」已实测：P09 / M5-3 / T2-Q1）；
  - **M3 触发条件未满足**（≥2 条稳定选错表 → 0 条）；**M5 触发**（明细月度聚合 60s 超时）；
- 建议下一步（不在本变更内）：
  ① 修 `dimension.yaml` 大区/省区声明（`level=2` → 两跳 path 前缀）或把 `dws_store_cate_day` 进 KB；
  ② P04 类「日均」分母提示词加固；③ 「会员日」加 alias 或在题面改「促销日」。
