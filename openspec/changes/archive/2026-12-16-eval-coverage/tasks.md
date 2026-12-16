# Tasks

## 1. G1 周环比（1 条）

- [x] 1.1 wow：本周 vs 上周（week_key 相邻周对比）—— 已落地 C19（W49 vs W48，期望 -10.44）
验收：期望值实跑得到；跑 3 次稳定

> yoy / sssg 已因缺数据停用（G7）；ytd 与 C13 等价无新考点；
> 环比因 11 月 22 天、12 月 8 天，算出的不是真月环比。
> 故本组只剩 wow 一条。

## 2. G2 指标覆盖（11 条）

> 选指标之前先跑一次覆盖统计：`SELECT name FROM metric_info WHERE enabled=1`
> 与现有 18 条里出现过的指标做差集，从差集中取 11 个。
> **不要凭印象选——要列出差集再挑。**

- [x] 2.1 attach_rate（连带率）—— C20，期望 8.4912
- [x] 2.2 channel_share（渠道占比）—— C22，线下 73.99% / 线上 26.01%
- [x] 2.3 customer_count（月活会员数）—— C24，期望 5000
- [x] 2.4 discount_rate（折扣率）—— C23，期望 9.67
- [x] 2.5 member_penetration（会员渗透率）—— C25，期望 62.01
- [x] 2.7 store_daily_avg_gmv（单店日均 GMV）—— C27，期望 14555.74

> **2.6 的完整历程（五次迭代 + 两个独立缺陷）：**
>
> | # | 改动 | 结果 | 失败点 |
> |---|---|---|---|
> | 1 | 原式 `SUM(gmv)/SUM(area_sqm)/COUNT(DISTINCT date_id)` | 4.8951 | 多除一次天数 |
> | 2 | 改 `SUM(gmv)/SUM(area_sqm)` | 0/5 | 跨粒度不一致；模型按 30 天摊得 78.97 |
> | 3 | 改 `.../COUNT(DISTINCT date_id)/(SELECT SUM(area_sqm) FROM dim_store)` | 0/3 | 结构对了，天数仍取 `DAY(LAST_DAY(...))`=30 |
> | 4 | description 加「不得用自然月天数，当前 22 天」 | 单跑 **3/3**、全量 **2/3**、补跑 **3/5** | 禁令生效，但暴露日期类型缺陷 |
> | 5 | 7 处时间字段补 `yyyyMMdd` 整数 / `'YYYY-MM'` 字符串类型标注 | **4/5** | 标注未生效；通过率靠月表命中比例上升 |
>
> **第 4 步证明了 description 的作用**：明确禁令后，模型再没写过
> `DAY(LAST_DAY(...))`，改用 `/22` 或 `COUNT(DISTINCT date_id)`。
>
> **但仍 flaky，根因与「天数」无关。** 按轮次拆开看：
>
> | 轮 | 底表 | 天数写法 | 日期条件 | 结果 |
> |---|---|---|---|---|
> | r0 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ |
> | r1 | `dws_store_day` | `COUNT(DISTINCT date_id)` | `date_id >= '2026-11-01'` | ❌ NULL |
> | r2 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ |
> | r3 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ |
> | r4 | `dws_store_day` | `COUNT(DISTINCT date_id)` | `date_id >= '2026-11-01'` | ❌ NULL |
>
> **走月表 + 写死 `/22` 的全对；走店日表 + 字符串日期字面量的全错。**
> `dws_store_day.date_id` 是 `int`，与 `'2026-11-01'` 比较时 MySQL 把字符串
> 转成整数 `2026`，`date_id >= 2026 AND date_id < 2026` 恒假 → 空集 → NULL。
> 这是**日期类型缺陷**，不是口径问题，也不是提示词遵循问题。
> 出现在 C26 r1/r4 各一次，与 C06 的 `COALESCE` 无关，是另一件事。
> 待修方向：在 `grain.yaml` 或元数据里标注 `date_id` 为 `yyyyMMdd` 整数，
> 让生成侧知道不能写日期字符串。修完再复跑 C26。
>
> **第 5 步：补完类型标注后复跑，4/5，仍未过门槛。**
> 已把 7 处 `date_id` / `month_key` 的 description 全部改写为含类型说明
> （`date_id` = `yyyyMMdd` 整数、`month_key` = `'YYYY-MM'` 字符串、不可混用），
> 重建知识库确认 `column_info.description` 与 `type`（`INTEGER` / `VARCHAR`）都已落库，
> 再跑 `--runs 5 --only C26`：
>
> | 轮 | 底表 | 天数写法 | 日期条件 | 结果 |
> |---|---|---|---|---|
> | r0 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
> | r1 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
> | r2 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
> | r3 | `dws_store_day` | `COUNT(DISTINCT date_id)` | `date_id >= '2026-11-01'` | ❌ NULL |
> | r4 | `ads_store_month` | `/22` | `month_key='2026-11'` | ✅ 107.6926 |
>
> **4/5 —— 4 次命中月表、1 次落到店日表。改完标注后唯一踩到 `date_id` 的那一轮，写的还是日期字符串。**
>
> 这一轮最重要的发现是**样本构成变了，通过率没变**。前 5 轮是 3 轮月表 + 2 轮店日表
> （3/5）；这 5 轮是 4 轮月表 + 1 轮店日表（4/5）。店日表命中一次错一次，
> 通过率的提高来自「走月表的比例从 60% 涨到 80%」，**不是标注生效**。
> 用 `--runs 5` 这种小样本判「修好了」会被这个构成漂移骗过去。
>
> 标注为什么没生效，已排除「DB 没更新」：`column_info` 里 `description` 与 `type`
> 都是新的，向量也重建了（`column 72/72`、`metric 17/17`）。剩下的可能：
> `filter_table` 这个 LLM 过滤节点会重写 `table_infos` 的列清单，而
> `generate_sql` 拿到的 `table_infos` 是 `yaml.dump` 整表（含 `type` / `description`），
> 所以字段说明确实在 prompt 里；问题在于**「不要写日期字符串」是一条否定式约束，
> 而 prompt 里没有任何一处针对它的正向替代写法**（`add_extra_context` 的
> `_time_section` 只在 `resolve_time` 命中时才给 `date_id BETWEEN` 提示，
> 而 `2026 年 11 月` 这类绝对时间永远进不了 `TIME_WORDS` 词表）。
> 即：**该给正向模板的那一格是空的**，模型只能自己编日期写法。
>
> 故 2.6 仍未勾。修法不是继续加 description，而是让绝对时间也注入
> `date_id BETWEEN {start} AND {end}`（`resolve_time` 扩绝对月/年，或
> `add_extra_context` 从 `as_of` 兜底）。这属于生成链路改动，不在本变更内。
>
> **根因不在口径，也不在元数据：`resolve_time` 不解析绝对时间**
> （"2026 年 11 月"不命中 `TIME_WORDS`），故 `_time_section` 不出现，
> 模型拿不到 `date_id BETWEEN 20261101 AND 20261130` 的正向模板。
> 修法在生成链路，见后续变更 `absolute-time-parse`。
>
> 本条已移出本变更，见文末「已移出」。（2.6 历史上是单跑 3/3、全量 2/3、
> 补跑 5 轮 3/5、类型标注后 5 轮 4/5：始终 flaky，未过门槛。）
- [x] 2.8 store_month_rank（店均月销排名）—— C28，ranking，上海 11 家店名次 3/3 一致
- [x] 2.10 topsku_concentration（TopSKU 集中度）—— C30，期望 2.4121
- [x] 2.11 total_orders（订单量）—— C21，期望 885976

> **2.9 未完成的原因（比 2.6 更值得记一笔）：**
> `target_achievement` = `SUM(dws_store_day.gmv)/SUM(fact_target.target_gmv)`。
> `fact_target` 是**门店×月**粒度（唯一键 `[store_id, month_key]`），
> `dws_store_day` 是**门店×日**。直接 JOIN 后，每家店 22 行的 gmv 对上
> 同一行 target，`SUM(target_gmv)` 被重复累加 22 次。
> 实测：naive JOIN = **4.33%**，子查询先聚合 = **95.31%**，4.33 × 22 = 95.26 ≈ 95.31。
> **关键点：`fanout_guard` 没拦住这个写法。** 它判的是「连接键是否覆盖右表唯一键」，
> 而 `ON d.store_id=t.store_id AND t.month_key='2026-11'` 里右表的连接键是
> `[store_id, month_key]`，恰好等于声明唯一键 → 判为"不扇出"，放行。
> 但真正的扇出来自**左表粒度比右表细**（22 行对 1 行），守卫只检查右表，
> 看不到这个方向。这是 fanout_guard 的一个盲区，建议单列跟进。
> 2.9 暂不勾。
>
> **依赖「不可加度量」守卫，见后续变更 `non-additive-guard`。**
>
> 本条已移出本变更，见文末「已移出」。（2.9 是未写用例：JOIN 扇出，守卫拦不住。）

## 3. G3 明细查询（4 条）

> 本节 4 项已移出，见文末「已移出」。
> 原因：写 G1/G2 的过程中照出 6 个系统缺陷（见 verification），
> 其中 4 个属于生成链路与守卫能力，不是评测集能修的。
> 继续补用例只会照出更多缺陷，而缺陷已经积压到该修的时候了。

## 4. G4 多轮追问（3 条）

> 本节 3 项已移出，见文末「已移出」。

## 5. G5 时间词扩展（3 条）

> 本节 3 项已移出，见文末「已移出」。

## 6. G6 歧义与拒答（2 条）

> 本节 2 项已移出，见文末「已移出」。

## 7. G7 指标层停用 + 自动重开检测（3 项配置 + 1 条测试 + 1 次重建）

- [x] 7.1 `yoy` 置 `enabled=0`，
`disabled_reason: 缺 2025 年数据，口径无法执行；补造后应重新启用`
- [x] 7.2 `sssg` 同上
- [x] 7.3 `closure_rate` 置 `enabled=0`，
`disabled_reason: dim_store.close_date 全为 NULL；补数后应重新启用`
- [x] 7.4 新建 `tests/test_disabled_metrics.py::test_disabled_metrics_still_justified`
对每个停用指标，按其"重开条件"执行检查 SQL；
若条件已满足（查到 > 0 行）→ **FAIL**，并在错误里说明该改回 enabled=1
检查表：
yoy / sssg     → SELECT COUNT(*) FROM dw.fact_order WHERE date_id < 20260101
closure_rate   → SELECT COUNT(*) FROM dw.dim_store WHERE close_date IS NOT NULL
验收：临时造一行 2025 数据 → 测试必须 FAIL（阳性对照，验完删掉）
- [x] 7.5 改完重建知识库：`uv run python app/scripts/build_meta_knowledge.py`
验收：`SELECT name, enabled FROM metric_info WHERE name IN ('yoy','sssg','closure_rate')`
→ 三者 enabled=0；且 Qdrant 里 metric 向量数从 20 变为 17
- [x] 7.6 同步 AGENTS.md 的「24 指标，20 启用」→「24 指标，17 启用」
说明：探针⑥ 不校验这个数（它只守 12 组注册数字），
且探针② 校验的是 Qdrant 点数与 meta 的一致性，
停用+重建后两边都是 17，② 仍绿——**所以文档这处不会被任何探针发现**。

## 8. 覆盖与验收

- [x] 8.1 更新 EVAL-COVERAGE-TAIL.md 的矩阵，确认六个空格填满
验收：六个空格逐格有结论（wow ✅ C19 / yoy、sssg ⛔ 数据不支持 / ytd ⏭ 与 C13 等价 /
指标覆盖 ✅ 15/17 / 明细、多轮、时间词、歧义 → eval-coverage-2）。
快照已搬入 `verification.md` 第七节（7.1 矩阵 + 7.2 逐格结论 + 7.3 净增）。
- [x] 8.2 `--runs 3` 全量跑，逐条记录结果
验收：`eval/results/20261216-163407.json`，runs=3，**28/28**，
chain 23/23、scope 5/5、known_fail 1/1（C13）、flaky 1 条（C26 2/3）。
- [x] 8.3 现有 18 条数值不变
验收：C01–C18 全部 3/3，无一条 flaky，与扩容前逐条一致。
- [x] 8.4 pytest / 探针七条 / 自检
验收：pytest **138 passed**；探针 **6 OK / 1 FAIL**（④ 因本变更未勾项而 FAIL，
归档后转 OK）；`check_contracts --self-test` **SELF-TEST PASS**。
- [x] 8.5 写 verification.md（含覆盖矩阵快照）
验收：七节齐备——① 已落地用例 ② C26 修复记录 ③ 已知缺陷 ④ 待办
⑤ 系统缺陷表（6 条）⑥ 构成漂移 ⑦ 覆盖矩阵快照。
- [x] 8.6 删除 EVAL-COVERAGE-TAIL.md
验收：删除前确认矩阵快照已进 `verification.md` 第七节，删除后文件不存在。
- [x] 8.7 更新 roadmap/11 里 `dim_month` 的重开条件
验收：该条原本不在 roadmap/11，实际落在 `SEMANTIC-GAP-TAIL.md` 批次 D 的 D0。
两处都已改：D0 原口径「18 条 / 54 条 SQL 下 ≤1 次不做」作废，
改为「**待 `eval-coverage-2` 完成（41 条）后，用 41 条 × 3 轮重跑观测**」；
roadmap/11 待升级项表补 `dim_month` 一行指向同一口径。

## 已移出（不属于本变更，见 eval-coverage-2）

> 以下 14 项原计划在 `eval-coverage` 内完成，于 2026-12-16 移出。
> 原因见 `verification.md` 第五节：写 G1/G2 的过程中照出 6 个系统缺陷，
> 其中 4 个属于生成链路与守卫能力，必须先修，否则这些用例的 gold 是错的。
>
> **本节不用复选框**——它们不是本变更的任务。用 `- [ ]` 会让探针④
> 一直红灯，而那个红灯的含义（"本变更还有活没干完"）是错误的。

- 2.6 `sales_per_sqm`（坪效）→ 根因是 `resolve_time` 不解析绝对时间，
  修法见 `absolute-time-parse`
- 2.9 `target_achievement`（达成率）→ 依赖不可加度量守卫，
  见 `non-additive-guard`
- G3 明细查询 4 条（3.1–3.4）→ `eval-coverage-2`
- G4 多轮追问 3 条（4.1–4.3）→ `eval-coverage-2`
- G5 时间词扩展 3 条（5.1–5.3）→ `eval-coverage-2`
- G6 歧义与拒答 2 条（6.1–6.2）→ `eval-coverage-2`
