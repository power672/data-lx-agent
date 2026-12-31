# 数据档位 L0 → L1（300 店 × 90 天，2026-09-10 ~ 12-08）

## Why

当前基线是 **L0**：100 店 × 30 天（20261109 ~ 20261208），118 万单 / 543 万行。
30 天窗口**只跨 1 个月**、且起点在 11-09 —— 导致三类能力实测做不了：

- **月环比**（`wow` 的月粒度 / `mom` 类问句）没有两个月可比 → 只能靠模板硬算或漏答；
- **季度空窗**（C38 问 2026 Q3）在 L0 下「碰巧为空」，但那是**数据范围外**，
  不是「时间词解析对」—— 一旦窗口扩大，这条用例的考点就被数据填满而失效；
- **门店数是 100、只有 5 大区 15 省区 25 城市** 的结构下，按大区/省区的离群检测
  样本组偏小（`anomaly.yaml` 的 `min_group_size 5` 贴着边界）。

L1 把三件事一次到位：**300 店**（更接近连锁真实规模）、**90 天**（跨 9/10/11/12 四个月，
月环比成立、W37~W50 十四周）、**2026-09-10 ~ 12-08**（9 月 21 天 + 10 月 31 + 11 月 30 + 12 月 8）。

## 基线（改之前，2026-12-30 01:xx 记录）

| 项 | 值 |
|---|---|
| L0 manifest sha256 | `697dd4ab886595baa92d72cbdf73f62caaf0579a292b06f9bbb1ce004d141778` |
| L0 manifest 关键值 | 100 店 · 30 天 · 300 单/天 · seed 42 · 20261109~20261208 · fact_order 1,180,646 · fact_order_line 5,427,945 · dws_store_day 3,000 · dws_store_cate_day 27,000 · ads_store_week 500 · ads_store_month 200 · fact_target 200 · gmv 42,574,003.24 · elapsed 407.2s |
| 最新 full eval JSON | `data-lx-agent/eval/results/20261229-205115.json`（`--runs 3`，total 41） |
| 评测 | pass@3 **41/41** · pass^3 **34/38** · 未测 3（C09 / C11 / C22，`round_degraded=filter_table_timeout`）· flaky 4（C02 / C18 / C19 / C33）· known_fail C13 |
| pytest | **430 passed** |
| 三态 | **55 / 23 / 0 / 78** |
| 归档 | **83** |

## What Changes

### 一、两个已定决策（Owner 拍板）

1. **`closure_rate` 本轮不启用** —— L1 会造出闭店数据（`dim_store.close_date` 非 NULL），
   停用理由「close_date 全为 NULL」不再成立。但启用还缺 4 步（期内口径 / 期初门店数算法 /
   评测用例 / 启用连锁），所以：
   - `tests/test_disabled_metrics.py` 的 `REOPEN_CHECKS["closure_rate"]` 从
     「有闭店 → pytest.fail」改成 **「有闭店 → 提示 Owner 复核」**（warn，不删测试；
     判据仍是可执行的 SQL，只是把「必须改回 enabled」降级成「该复核了」）；
   - `conf/meta_config_chain.yaml` 的 `closure_rate.disabled_reason` 改为
     「L1 已有闭店数据；口径 / 评测未验收，暂不启用（见 roadmap/11）」；
   - **`enabled` 仍 `false`** → 启用数保持 17（探针② 17/17、探针⑥ 第 13 组不变）。
2. **重名接受，GROUP BY 用 store_id** —— L1 300 店里 59 个店名重复、132 家店受影响
   （如「上海解放路店」×4）。门店名的唯一性不再成立，所以：
   - 口径上「按门店分组」一律 `GROUP BY s.store_id`（生成侧模板本来就是这样：
     `plan_analysis.py` 的 `dim_key = "s.store_id"`、`dim_expr = "s.store_name"`）；
   - 评测侧 `eval/cases_chain.yaml` 里 `GROUP BY s.store_name` 的 gold 改成
     `GROUP BY s.store_id, s.store_name`（**等价**：同店 name 唯一于 id；不改结果行数/名称，
     只是不再把同名店并成一行）。

### 二、改数据之前必须先改的 5 处

| # | 文件 | 改什么 |
|---|---|---|
| a | `data-lx-agent/tests/test_disabled_metrics.py` | `closure_rate` 重开判据从 fail → 提示复核（warn） |
| b | `data-lx-agent/conf/meta_config_chain.yaml` | `closure_rate.disabled_reason` 改写；`enabled` 仍是 false |
| c | `data-lx-agent/eval/cases_chain.yaml` | **C38** 的 7–9 月窗口换到 L1 之前（→ 2025 Q3）；`GROUP BY store_name` → `GROUP BY store_id, store_name` |
| d | `data-lx-agent/eval/run_eval.py` | 结果 JSON 顶层加 `data_profile` / `data_version`（manifest 的 sha256） |
| e | 本 proposal | 4 个已知坑 + 2 个决策（见下节） |

### 三、4 个已知坑（L1 数据变化的副作用）

1. **闭店（`closure_rate`）**：L1 造数 `closed = rng.random() < 0.02` → 300 店里 15 家闭店
   （实测：S00009 上海美食街店 20251011 … S00260 重庆步行街店 20250706，营业 285）。
   `test_disabled_metrics_still_justified` 的 `REOPEN_CHECKS["closure_rate"]` 会查到
   `close_date IS NOT NULL` → n>0 → 原本必红。**决策**：不启用，改「提示复核」。
2. **重名**：L1 59 个店名重复、132 店受影响（上海 38 店只有 12 个店名）。任何按
   `store_name` 分组的 gold 会把同名店并成一行 → 行数变、值变。**决策**：接受重名，
   `GROUP BY` 用 `store_id`；gold 改成 `GROUP BY s.store_id, s.store_name`。
   ⚠️ 模型侧生成 SQL 本来就用 `s.store_id` 分组（模板 `dim_key`），只有 gold 要改。
3. **知识库**：`dim_product` / `dim_member` 的 `rng_dim` 序列随 `--stores` 变化而**全变**
   （`build_stores` 多抽了 200 次随机数 → 后续 product/member 的随机值整体位移），
   `dim_store` 也变（S00066 在 L0 是「长沙老城区店」，L1 变成 S00198）。而
   `meta.column_info.examples` 里存的是**造数时的样例值**，所以必须
   **重建知识库**（`build_meta_knowledge -c conf/meta_config_chain.yaml`），
   否则召回/示例值全是旧数据。
4. **C38（empty 用例）**：C38 问「2026 年第三季度全国销售额」、`judge: empty`、gold
   `date_id BETWEEN 20260701 AND 20260930`。L1 窗口 2026-09-10 ~ 12-08 **覆盖了 9 月 10~30 日**
   → Q3 区间会**非空** → `empty` 判 FAIL。**决策**：把 C38 的问句 + gold 换到 L1 之前
   （2025 Q3 → `20250101`/`20250930` 区间，L0 与 L1 都覆盖不到），考点仍是
   「季度这个相对时间词 → 空」，不依赖造数窗口。

### 四、造数

```
uv run python -m app.scripts.seed_chain_data --stores 300 --days 90 \
  --orders-per-day 300 --end-date 20261208 --out data/chain_l1
```

预期（上一窗只读推算）：300 店 / 285 营业 / 15 闭店；fact_order **9,747,652**；
fact_order_line **44,784,840**；dws_store_day 25,650；dws_store_cate_day ~230,850；
ads_store_week 3,990；ads_store_month 1,140；dim_date 90；估时 ~56 分钟。
对账：`uv run python -m app.scripts.check_seed_data --manifest data/chain_l1/manifest.json`

⚠️ **binlog**：造数前 `SHOW BINARY LOGS` 实测已 1.5 GB+，`expire_logs_days=0`（永不过期）。
造数前先 `RESET MASTER`（备份后的做法：先 `SHOW BINARY LOGS` 记名，做前确认），
做完恢复常规（`expire_logs_days` 不设 → 保持现状，只清旧 binlog）。
⚠️ `innodb_buffer_pool_size=128M`、`max_allowed_packet=64M` —— 只影响速度，不影响正确性。

### 五、评测（已跑，2026-12-30）

`--runs 3` 全量 41 条 → `eval/results/20261230-220814.json`（`data_profile=L1`，
`data_version=0f9a8b5b1f1f2103676e6b1071c8cc7ea7930e7faacfc57c96c646733fd8e010`）：

| 指标 | L0 基线 | L1 实测 |
|---|---|---|
| pass@3 | 41/41 | **38/41（92.7%）** |
| pass^3 | 34/38 | **32/40** |
| 未测 | 3（C09/C11/C22） | **1（C11 partial）** |
| flaky | 4（C02/C18/C19/C33） | 5（C02/C25/C30/C32/C37，均 2/3） |
| known_fail | C13 | C13（2/3 flaky，仍不计入） |

**3 条失败逐条归因（均属数据量变化，非回退）**：

1. **C08**（2026 年 11 月销售额 Top3 品类，rows，1/3）—— `gold_sql` 在
   `fact_order_line` 上做月度全扫：L1 单月 1,630 万行，撞 `max_execution_time=60s`
   抛 3024（`gold_sql 执行失败`）。单跑 32s，评测并发下超限。
2. **C33**（2026 年 11 月 Top5 商品，ranking，0/3）—— 模型 SQL 走 `dim_date` 月筛
   + 300 个 `store_id IN (...)` 形态，`fact_order_line` 全扫 4,478 万行 → 60s 超时。
   模型 SQL 是本项目生成侧写法（非 gold 问题）。
3. **C26**（2026 年 11 月坪效，exact，0/3）—— **口径分歧**：指标 formula
   `SUM(dws_store_day.gmv)/COUNT(DISTINCT date_id)/(SELECT SUM(area_sqm) FROM dw.dim_store)`
   的分母含 **15 家已闭店门店的面积**（40,890 全店 vs 39,064 在营），算出 **101.39**；
   gold 是 `SUM(gmv)/SUM(s.store_id 联接的 area)` = **106.1291**（= 在营口径）。
   L0 时 100 店全在营，公式与 gold 一致（107.69）；L1 有闭店后才分叉。

**决策（本轮不修）**：3 条均记入待升级项与文档，不改指标 formula、不改 gold、
不放宽超时门槛。理由：C08/C33 是 `fact_order_line` 全扫的**性能/口径**问题
（应改走 `dws_store_cate_day` 预汇总或放宽超时，属另一次变更）；
C26 的 `sales_per_sqm` 分母是否排除闭店是**口径决策**（Owner 定），
且 L1 只 15 家闭店、影响 4.5% 数值。

### 六、文档数字（只改真变了的，先核实）

100→300 店、30→90 天、118 万→~975 万、543 万→~4,478 万、W46–W50→W37–W50、
「L1 未实施」→ 已实施、月环比 ❌→✅。先核原文再改，不凭印象。

## What Does Not Change

- **`enabled` 仍 17 个**（closure_rate 不启用）；24 指标不变
- **不改基线**（`skip_specs: true`），不动 `openspec/specs/`、`archive/`
- **不改 specs 契约**、不改 L0 的 `data/chain_l0/manifest.json`
- 不改节点数（18）、不改归档数（83）、不改三态（55/23/0/78）
- 不做 git 写操作

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `seed_chain_data --stores 300 --days 90 --orders-per-day 300 --end-date 20261208 --out data/chain_l1` | 写出 `data/chain_l1/manifest.json` |
| 2 | `check_seed_data --manifest data/chain_l1/manifest.json` | 全部 PASS（300 店 / 285 营业 / 15 闭店） |
| 3 | `build_meta_knowledge -c conf/meta_config_chain.yaml` | 知识库重建（column 72 / metric 17） |
| 4 | `run_eval --file eval/cases_chain.yaml --runs 3` | 记录 pass@3 / pass^3 / 未测 / flaky；结论写回 |
| 5 | `pytest tests/ -q` | 430 + 改后条数（含 test_disabled_metrics 仍 2 条） |
| 6 | 八条探针 | 全 PASS（14 组数字 + 三态 3 处一致） |
| 7 | `check_evidence --specs` | **55/23/0/78** 不变 |
