# Tasks

## 0. 前置：先看分布，再定阈值

- [x] 0.1 跑 W49 vs W48 的 100 家门店周环比分布（只读 SQL，不改文件）
  - min -22.04% / p10 -14.10% / p25 -12.59% / p50 -10.21%
  - p75 -8.39% / p90 -6.86% / max +2.11%
  - mean -10.42%，σ(pop) 3.221%，CV 30.9%
- [x] 0.2 数各阈值会标出多少家
  - ≤-50% → **0**；≤-30% → **0**；≤-20% → 1；≤-15% → **3**；≤-12% → 29；≤-10% → 54
  - ⚠️ -50% / -30% 是**死阈值**：min 只有 -22.04%，永远标 0 家。
    如果当初直接拍 -30%，评测会「空集对空集永远 PASS」，等于没有用例。
- [x] 0.3 反查 ≤-20% 那 1 家的绝对额
  - 贵阳中山路店 -7,106.74，**同时是降幅绝对额最小的一家**
  - 结论：小店分母小，同样的绝对波动被放大成大的百分比。
    单条样本无法区分「异常」与「噪声」，故不取 -20。
- [x] 0.4 确认「骤降」不是真实业务事件
  - 周对整体环比：W47vsW46 -7.73% / W48vsW47 -0.90% / W49vsW48 **-10.44%**
  - 逐日 GMV 无断崖，每周固定形态（周一~四 120 万 / 周五 180 万 / 周六 170 万 / 周日 120 万）
  - 结论：整体在缓慢下滑，3 家被标出只是跌得比同伴多一点，**不是业务事件**
- [x] 0.5 定阈值 **-15**
  - 落在 min(-22.04) 与 p10(-14.10) 之间，是分布的自然断点
  - 与 `mean − 1.5σ = -15.25%` 互证（两种独立算法给出同一量级）
  - 标记 3 家 / 100 家 = 3%，可人工复核

## 1. 声明文件与加载器

- [x] 1.1 新建 `conf/anomaly.yaml`
  - `wow_drop`：metric=wow / granularity=week / operator="≤" / value=-15
  - `basis` 段写清分布的四个关键数字与「为什么不是 -20」
  - `min_abs_impact: 0`（不启用）——现有数据下加不加 1 万门槛都是那 3 家，
    引入未经数据验证的参数只会多一个不可解释的自由度
- [x] 1.2 新建 `app/agent/anomaly_map.py`
  - `load_anomaly_thresholds()`：`@lru_cache(maxsize=1)`，与 dimension_map 同模式
  - `threshold_for(name)`：按名取**已启用**条目，未启用也算错
  - `AnomalyDeclarationError`：缺 value / operator 不是 ≤ ≥ / min_abs_impact 非数字 → 抛
  - operator 规范化：`<=` / `≤` → `≤`；`>=` / `≥` → `≥`；其余抛
- [x] 1.3 验证不进 meta 库
  - `truncate_all` 硬编码清 4 张表，阈值进库会在重建知识库时丢失
  - 阈值是**人的运营判断**，不是知识库能重建的产物

## 2. plan_analysis 重构

- [x] 2.1 抽 `_window_values(dim_name, t1, t2, ctx)` → `(params, v_base, v_cmp, diff_expr, join_sql)`
  - 共用部分：两窗 CASE WHEN + IFNULL + 差值外层括号 + JOIN 拼装
  - 不连「判定」一起抽：贡献度有分母 + ORDER BY + LIMIT，异常只有阈值过滤，
    硬抽会让 if 分支比公共部分还长；不抽则 4 维度 × 2 builder 复制 8 份，必漂
- [x] 2.2 事实表上下文分两套
  - `_MONTH_CTX`：`ads_store_month a` / `a.month_key` / `a.gmv` / 无额外 JOIN
  - `_WEEK_CTX`：`dws_store_day a` / `d.week_key` / `a.gmv` / `JOIN dim_date d ON a.date_id = d.date_id`
- [x] 2.3 新增 `build_anomaly_sql(dim_name, base_key, cmp_key, threshold, operator, min_abs_impact)`
  - 5 列：维度 | 上周 | 本周 | 变化率 | 差额
  - **无 ORDER BY / LIMIT**（异常表没有「前 N」概念，有几家报几家）
  - 阈值过滤写 **HAVING**，不写 WHERE
  - 变化率分母 `NULLIF(v_cmp, 0)`：上周零行 → NULL → 不进结果集（新开/复业不是骤降）
- [x] 2.4 `_month_key_of` → `_period_key_of(key, granularity)`
  - week：`\d{4}-W\d{2}`；month：`\d{4}-\d{2}`；其余 None
  - **双向校验**：`('2026-W49','month')` → None（不将就）
  - 两个 caller 都改（`_GRAN_FIELD` 映射 week→week_key / month→month_key）
- [x] 2.5 命中条件扩展
  - 新增 `_ANOMALY_WORDS = (骤降, 暴跌, 异常, 掉得最多)`
  - 新增 `_hit_anomaly_intent(query)`（与贡献度共用 `_OBJECT_WORDS`）
  - **先判异常（week）再判贡献（month）**——顺序反了异常路径永远走不到
  - 分流判据是 `granularity == 'week'`，**不靠词表区分「掉得最多」**

## 3. 评测同源校验（本变更的机制核心）

- [x] 3.1 `eval/run_eval.py` 新增 `_check_anomaly_threshold(case)`
  - 用例无 `anomaly_threshold` 字段 → 跳过（其余用例与阈值无关，不该被拖下水）
  - 有字段 → 读 `threshold_for('wow_drop')['value']` 比对，不一致返回差异说明
  - 配置读不出来也算不一致（返回说明而不是抛）
- [x] 3.2 `_load_cases` 里调用，结果写入 `c['_threshold_mismatch']`
  - 放在 `--only` / `--limit` 过滤**之后**：单跑时只校验被选中的用例
  - 不 raise、不移除用例——让它以**正常 FAIL 形态**出现在报告里
- [x] 3.3 `_run_case` 开头检查 `_threshold_mismatch`
  - 命中则直接返回 FAIL，**连图都不跑**（跑一遍要几十秒 + LLM 额度，结论已定）
- [x] 3.4 反证（见 §6）

## 4. 评测用例 C42

- [x] 4.1 定 `judge: result_set`
  - 输出 1 维 + 4 度量，`exact`/`single` 只认单值（3 行必 FAIL）；
    `rows`/`ranking` 只留第一列 + 第一列数值（丢 2 列）；
    只有 `result_set` 能验「5 列都在 + 恰好那 3 家 + 每行 4 个数」
- [x] 4.2 定 `as_of: "20261206"`（**不是** C41 的 20261208）
  - ⚠️ 20261208 落在 W50 内，而 W50 只有 2 天数据 → 2 天比 7 天 →
    环比恒约 -67% → 实测 **100 家全部被标记**
  - 20261206 = W49 最后一天，两窗各 7 天 → 3 行
  - 这个差异暴露了「模板不校验两窗天数对等」的缺陷（Risks 1，本次未修）
- [x] 4.3 定问句「本周哪些门店销售额比上周骤降了」
  - 必须含「比上周」：`_has_compare_intent()` 要求有「比/对比/相比/vs」，
    否则 `compare_with=None`，异常分支不命中
  - 实测：「本周哪些门店销售额骤降了」→ compare_with=None（退回模型）
- [x] 4.4 加 `anomaly_threshold: -15`
  - **改 conf/anomaly.yaml 时必须同步改这里 + gold_sql**（三处是一种事的三种写法）
- [x] 4.5 gold 5 列同形、无 ORDER BY / LIMIT，`HAVING 变化率 <= -15`
- [x] 4.6 实测 3 行，与模板结果集逐行一致
  - 上海新城店 107691.97 / 89488.84 / -16.90 / -18203.13
  - 贵阳中山路店 32244.81 / 25138.07 / -22.04 / -7106.74
  - 石家庄万达广场店 76867.14 / 63178.47 / -17.81 / -13688.67

## 5. 单测（6 条）

- [x] 5.1 `test_threshold_comes_from_declaration` — 换配置 → SQL 跟着变
  - 断言「SQL 里的阈值 == 配置值」，**不是**「SQL 里有 -15」
  - 后者把测试和配置绑死，配置一改测试就红，逼着人改测试 → 测试退化成配置的回声
- [x] 5.2 `test_threshold_filter_uses_having_not_where` — 过滤必须在 HAVING
  - WHERE 段里不许出现「变化率」或 `<=`（实测会 1064）
- [x] 5.3 `test_anomaly_sql_has_no_order_or_limit` — 无 ORDER BY / LIMIT
  - 同时反向钉住贡献度模板**必须**有，防止将来被「统一掉」
- [x] 5.4 `test_period_key_matches_granularity` — 键与粒度双向校验
  - `('2026-W49','month')` → None、`('2026','month')` → None、`('2026-11-30','week')` → None
- [x] 5.5 `test_dropped_most_routes_by_granularity` — 「掉得最多」按粒度分流
  - 同一句问句、只换粒度：week → anomaly（有「变化率」无「占总差比例」），
    month → contribution（相反）
- [x] 5.6 `test_bad_declaration_raises` — 声明写坏必须炸
  - ① 缺 value ② operator 写成 `=>` ③ enabled:false 却按名取 ④ 名字不存在

## 6. 验证

- [x] 6.1 6 条新单测：`6 passed`
- [x] 6.2 全量单测：**220 passed**（214 → 220）
- [x] 6.3 C42 单跑：`[PASS] 3 行完全匹配（多重集）`，0.09s（说明未调 LLM）
- [x] 6.4 日志确认 `generate_sql` 未进图
  - `plan_analysis：命中异常意图，维度=门店，窗口=2026-W49 vs 2026-W48，阈值=≤-15（来自 conf/anomaly.yaml 的 wow_drop），SQL 由固定模板生成（未调用 LLM）`
- [x] 6.5 守卫与扇出检测
  - `parse_sql` / `assert_readonly` / `assert_single_statement` / `assert_no_cartesian` /
    `assert_no_dangerous_functions` 全过；`detect_fanout + detect_non_additive` = `[]`
- [x] 6.6 **反证：把 -15 改成 -30，C42 应 FAIL 并报阈值不一致**
  - 实测：`[FAIL] C42 阈值不一致: 用例 C42 声明 anomaly_threshold=-15，conf/anomaly.yaml 的 wow_drop.value=-30`
  - 改回 -15 → PASS
- [x] 6.7 **反证 2（更关键）：-15 改成 -16，结果集仍是那 3 行**
  - 实测：阈值 -15 → 3 行、-16 → 3 行、-17 → 2 行
  - 即「只比结果会 PASS」的静默失效场景真实存在；配置校验把它拦下了

## 7. 全量评测

- [x] 7.1 跑 40 条（39 + C42）：**38/39 = 97.4%**，known_fail 1/1（C13）
  - 唯一 FAIL 是 **C31**（订单明细 Top20）：`缺少 20 行; 多出 20 行（期望 20 行，实际 20 行）`
    —— 行数对、集合全不同，是 Top20 边界并列导致的老 flaky
- [x] 7.2 判定 C31 **不是本变更回归**，两条依据：
  - ① 对 C31 问句，`_hit_anomaly_intent` = False、`_hit_change_intent` = False、
    `_match_dimension` = None → `plan_analysis` 直接 `return {}`，**不可能受影响**
  - ② 单跑 C31 → `[PASS] 20 行完全匹配（多重集）`，62.51s
  - ③ `AGENTS.md` 早已登记 C31 为 flaky（2/3），本次行为与登记一致
  - **没有改成 known_fail**——那是「已知且不打算修」，而这是真信号

## 8. 文档与计数

- [x] 8.1 `AGENTS.md`：单测 214 → **220**、评测基线 39 → **40** 条、
  通过率 38/38 → **39/39**
- [x] 8.2 `README.md`：40 条 / 39/39 / chain 35 条（其中 C13 为 known_fail → 分母 34 + 5 = 39）
- [x] 8.3 `openspec/roadmap/README.md`：`| 评测 | 40 条护栏 39/39 |`、`> 39/39 不含 C13`
- [x] 8.4 `openspec/roadmap/11-进度总览.md`：
  - 评测层 40 条 39/39；「现 39 条」→「现 40 条」；「现 38 条」→「现 40 条」
  - 剩余工作第 4 行：勾掉「异常：环比骤降」、成本 1.5 天 → **1 天**、
    状态改「进行中（第 5 步是下一项）」
  - 待升级项新增两条（见下）
- [x] 8.5 待升级项两条已记
  - ① 异常模板不校验「两窗天数是否对等」（W50 只有 2 天 → 100 家全标）
  - ② 异常阈值 -15 的依据是当前造数分布，真实数据需按同样方法重推
- [x] 8.6 `scripts/check_contracts.py`：**7/7 OK**
  - 探针⑥「文档数字一致」12 组全过（曾因我在「共 52 个。」后插入括号导致句式断裂，
    FAIL 一次 `正则命中 0 处`，已改为句末括注，复跑 OK）

## 9. 未做（明确排除，不是遗漏）

- [x] 9.1 **未新增图节点**（仍 18 个）。复用 `plan_analysis`：它的 invariant
  「不调用 LLM」对新分支同样成立，不像第 3 步那样必须加节点
  （`generate_sql` 的 invariant 明写「调用 LLM」，在它内部加分支会让那句话变假）。
- [x] 9.2 **未做「跨店离群」**（M4 第 5 步）。本步只做「与自己的上周比」，
  跨店横截面比较（同一周内谁离群）需要另一套统计口径，是独立一步。
- [x] 9.3 **未做涨幅异常**（`wow_spike`）。当前数据 max +2.11%，无上涨样本，
  做了也是空跑。方向由 `operator` 字段表达，加条目即可，不用改代码。
- [x] 9.4 **未修「两窗天数不对等」**。改它要动「什么问题该被回答」这个边界，
  属独立变更，已记 roadmap/11。

