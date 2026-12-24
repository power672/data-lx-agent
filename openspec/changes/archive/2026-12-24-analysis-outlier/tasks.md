# Tasks

> **补记说明**：本变更的代码与用例先于档案落地（commit `e126467`，2026-12-24）。
> 下表中每条 `[x]` 后面附的是**已经发生的事实**（实测数字、命令输出、失败记录），
> 不是计划。凡是事后才发现判断错了的地方，都在对应条目里直说。

## 1. 声明与模板

- [x] 1.1 `conf/anomaly.yaml` 加第二条阈值 `outlier_z`
  - `metric: gmv` / `granularity: month` / `operator: ">="` / `value: 2.0` /
    `min_group_size: 5` / `owner: owner` / `enabled: true`
  - `basis` 段写清实测依据：100 店按大区 5 组（39/22/16/13/10），组内
    z ∈ [-1.40, 2.98]，|z| ≥ 2 标出 6 家（6%）；3σ 恒为 0（最大 2.98），
    1.5σ 标 9 家偏多
  - `min_group_size` 默认 0 而非 5：`wow_drop` 这类时序阈值没有「分组」概念，
    给它塞 5 会让读的人以为它也在按组筛。加载器实测输出
    `wow_drop | op=≤ | value=-15.0 | min_group=0` /
    `outlier_z | op=≥ | value=2.0 | min_group=5`
  - 文件 91 → 113 行
  - 配套：`anomaly_map.py` 加 `min_group_size` 解析（默认 0、转 `int`、
    负数抛 `AnomalyDeclarationError`），文件 152 → 172 行

- [x] 1.2 `build_outlier_sql()` 两层 SQL + 7 列
  - 签名 `(dim_name, period_key, threshold, min_group_size=5,
    value_col="a.gmv", metric_label="门店值")`，与 `build_contribution_sql` /
    `build_anomaly_sql` 平级
  - 内层 8 列（门店/组名/门店值/组内均值/组内标准差/偏离度/组内百分位/组内店数），
    外层 `WHERE 组内店数 >= N AND 偏离度 IS NOT NULL AND 偏离度 >= 阈`，
    输出 7 列、`ORDER BY 偏离度 DESC`
  - 实测：大区 **6 家**、省区 **4 家**，与摸底数据逐行一致
    （温州步行街店 z=2.98 华东 / 武汉解放路店 z=2.66 华中 /
    成都万达广场店 z=2.31 西南 / 无锡人民路店 z=2.20 华东 pct=0.9737 /
    北京大学城店 z=2.13 华北 / 深圳老城区店 z=2.12 华南）
  - 三个必须踩对的点：
    - ① `STDDEV_SAMP` 不是 `STDDEV_POP`（n=1 时 SAMP→NULL / POP→0.0；
      n=5 时 SAMP 比 POP 大约 11.8%，湖北 212288 vs 189876）
    - ② `NULLIF` 必须在（n=1 时 σ 为 NULL，显式处理不靠三值逻辑推演）
    - ③ 组用 path 前缀两跳、拼 `CONCAT(anc.path,'%')` 不是 `'/%'`
      （`dim_org.path` 自带结尾斜杠，拼 `'/%'` 变双斜杠恒查不到）
  - 不复用 `_window_values`（时间窗 ≠ 分组窗），只复用 `_dim_params`
  - `plan_analysis.py` 503 → 875 行

## 2. 分流与闸门

- [x] 2.1 clarify 分流（组内店数 < 5 时反问）
  - `route_after_plan_analysis` 加 `if state.get("clarify"): return END`；
    条件边映射补 `END: END`。不加这条，clarify 写入后 `sql` 为 None →
    走 `extract_keywords` 而非 END，整条反问被绕过
  - 判定在**模板生成阶段**，不是执行后（执行后只拿到超阈值的店，数不出组里有几家）
  - 三种结局严格区分：组太小→clarify / 组够大有人超阈→SQL /
    组够大无人超阈→空结果**不** clarify
  - 文案三要素：组名+实际店数 / 为什么算不出 / 怎么办

- [x] 2.2 修 `build_group_size_sql` 的参数绑定缺陷（改 `_sql_quote`）
  - **原写法**：`WHERE a.month_key = :p AND ... = :g`
  - **实测报错**：`(sqlalchemy.exc.InvalidRequestError)
    A value is required for bind parameter 'p'` ——
    `DWMysqlRepository.execute_sql(sql)` 不支持参数绑定
  - **更糟的是失败方式**：`_run_outlier` 的 try/except 把它降级成
    「照常生成 SQL」只记 warning → **「组太小」闸门从未生效过**
  - **症状**：问「南昌哪些门店偏离同行」返回空表，用户读作「南昌没有离群店」，
    真相是「南昌只有 1 家店，算不出 σ」
  - **修法**：改 `_sql_quote()` 拼字面量（组名来自 `dim_org.org_name` 库内数据，
    注入面窄但仍转义）
  - **验证**：修前后对同一句问句——修前 `0 行空表`、修后
    `[stage] 样本不足：南昌仅 1 家店` + clarify 原文（见 4.6）

- [x] 2.3 `graph-manifest.yaml` 的 `plan_analysis` invariants 补 4 条
  - 三条分支判定条件不同（离群**不需要** compare_with）
  - 先判离群（唯一不需要对比窗口的分支），再判异常（week），最后判贡献（month）
  - 组太小写 clarify 不写 sql，由路由终止；组够大无离群则空结果不 clarify
  - 异常与离群阈值都从 `conf/anomaly.yaml` 读，代码里不写死数字
  - `state.py` 的 `analysis_intent` 注释补 `'outlier'`（+0 行）
  - **节点数不变（仍 18）**

## 3. 评测机制

- [x] 3.1 `run_eval` 泛化 `_check_declared_threshold`
  - `_check_anomaly_threshold` → `_check_declared_threshold`，
    加 `_DECLARED_THRESHOLD_FIELDS` 映射表支持 4 个字段：
    `anomaly_threshold` / `min_abs_impact`（wow_drop）、
    `outlier_threshold` / `min_group_size`（outlier_z）
  - 逐字段校验，`min_group_size` 走 `int()`、其余走 `float()`
  - 多条不一致**拼成一条返回**（`'；'.join(problems)`）
  - 实测：`{'id':'C43','outlier_threshold':2.0,'min_group_size':5}` → None；
    `outlier_threshold=2.5` → 报不一致；`min_group_size=3` → 报不一致；
    `anomaly_threshold=-16` + `outlier_threshold=2.5` → **两条问题拼成一条返回**
  - 旧名零残留：`grep -rn "_check_anomaly_threshold" --include=*.py .` → 无输出
  - 文件 938 → 983 行

- [x] 3.2 用例 C43 / C44
  - 均 `judge: result_set` / `as_of: "20261130"` /
    `outlier_threshold: 2.0` / `min_group_size: 5`
  - C43（大区，期望 6 家）、C44（省区，期望 4 家）
  - C44 真正验证的是**小组被正确排除**：省区 7 组不足 5 家
    （江西 1 / 贵州 2 / 河北 2 / 广西 3 / 安徽 4 / 天津 4 / 北京 4），
    本用例证明这些组不参与判定、且结果不是空表
  - `cases_chain.yaml` 929 → 1113 行（42 条）

## 4. 验证

- [x] 4.1 单测 11 条（231 passed）
  - `tests/test_outlier.py` 新建，393 行
  - 比原计划的 6 条多 5 条：SQL 形态、默认分组、参数校验各拆细，
    另两条专门钉住 2.2 那个真 bug
    （`test_group_size_sql_has_no_bind_params` /
    `test_group_size_sql_for_region_uses_two_hop`）
  - 全量：**231 passed**（220 → 231），`pytest tests/ -q`

- [x] 4.2 C43 / C44 单跑 PASS
  ```
  [PASS] C43 ... 偏离所在大区的同行 (r0, 29.51s) 6 行完全匹配（多重集）
  [PASS] C44 ... 偏离所在省区的同行 (r0, 21.80s) 4 行完全匹配（多重集）
  总准确率（不含 known_fail） 2/2 = 100.0%
  ```

- [x] 4.3 全量评测 41/41 PASS
  ```
  总准确率（不含 known_fail） 41/41 = 100.0%
    chain        36/36 (100%)
    scope        5/5 (100%)
  known_fail 1/1（只记录，不计入通过率）
  [GATE] PASS 41/41
  ```
  - 42 条 − C13（known_fail，属 chain）= 分母 41
  - **第一次跑出 40/41，C44 FAIL**：日志显示那次 C44 **没走固定模板**，
    模型自写 `CAST(gmv AS DECIMAL)`（默认 `DECIMAL(10,0)`，小数被截断），
    4 家门店全对上但数值差 0.26
  - `--only C44 --runs 3` 单跑 **3/3 全 PASS** → 判定 flaky 非回归，
    已记入 `AGENTS.md` / `README.md` / `roadmap/README.md` 的 flaky 清单
    （flaky 4 条 → 5 条），并把「评测 FAIL 无法区分真回归与 LLM 写法随机」
    那条待升级项的观测次数 3 → **4**

- [x] 4.4 反证①：`outlier_threshold` 2.0→2.5 → C43/C44 FAIL（已恢复）
  ```
  [FAIL] C43 阈值不一致: 用例 C43 声明 outlier_threshold=2.0，
         conf/anomaly.yaml 的 outlier_z.value=2.5。
         gold_sql 里的阈值是写死的常量，配置已漂移，本用例不再验证它自称的口径
  [FAIL] C44 同上
  总准确率 0/2 = 0.0%
  ```

- [x] 4.5 反证②：`min_group_size` 5→3 → C43/C44 FAIL（已恢复）
  ```
  [FAIL] C43 阈值不一致: 用例 C43 声明 min_group_size=5，
         conf/anomaly.yaml 的 outlier_z.min_group_size=3。
         gold_sql 里的组内最少店数是写死的常量，配置已漂移，本用例不再验证它自称的口径
  [FAIL] C44 同上
  ```
  - 两处配置均已恢复（`value: 2.0` / `min_group_size: 5`），复跑 **2/2 PASS**
  - 这条比反证①更重要：组大小从 5 改 3 会把 20 家小店拉进判定，
    但只要结果集碰巧不变就静默通过

- [x] 4.6 实测「南昌哪些门店偏离同行」→ clarify 文案含组名/店数/原因/建议
  ```
  [stage] 样本不足：南昌仅 1 家店
  === state.clarify ===
  南昌只有 1 家店，少于 5 家，无法计算组内分布（标准差在小样本上没有统计意义）。
  要不要改为按大区看，或直接看这几家店的绝对销售额？
  ```
  - 三要素齐：① 组名「南昌」+ 实际 1 家 ② 为什么算不出 ③ 怎么办
  - **同时推翻了一个错误假设**：原以为 `resolve_org` 不认 `dim_store.city` 的值，
    实测 `dim_org` 的 level=4 节点与 `dim_store.city` 的 25 个值**交集 25/25**、
    两向差集皆空，所以「南昌」能被正常识别成 level=4。
    闸门真正失效的原因是 2.2 那个绑定参数 bug，不是解析层。

## 5. 文档

- [x] 5.1 `roadmap/11` 记三条待升级项
  - ① **跨店离群只能标出「偏高」的一端**：右偏分布，负向 min z = -1.40，
    正向 1.5σ 标 9 家而负向 0 家。触发条件：接入真实数据后复查负向是否出现；
    或业务提出「找出低于同行的店」时换口径（对数变换 / 直接用 `pct ≤ 0.05`），
    **不要靠调小 N 硬凑**
  - ② **`ads_store_month.aov` 实为订单均价**：实测 `aov == gmv/orders`
    （100/100 误差 0.00），且**不等于** `gmv/customers`（100/100 全不等，
    最大差 26.19）。触发条件：任何按「客单价 = GMV/来客数」写口径的需求
  - ③ **离群「组大小」用业务范围算，不看权限辖域**（本次发现未修）：
    闸门数到华东 39 家放行，而受限身份下 `inject_scope` 把参与计算的店截成 6 家，
    σ 变成「这 6 家内部」的离散度、组名仍写「华东」。
    **⚠️ 修时不要拿 `state["org_scope"]` 去比**——本次试过一版把「上海+大区」
    错调成「省区」，已回滚
  - 表数据行 32 → 35，正文「其余 32 条」→「35 条」
  - 「评测 FAIL 无法区分真回归与 LLM 写法随机」观测次数 3 → 4

- [x] 5.2 文档数字同步
  - `AGENTS.md`：单测 220 → **231**、评测 40 → **42** 条、
    通过率 39/39 → **41/41**、flaky 4 → 5 条（加 C44）
  - `README.md`：42 条 / 41/41 / chain 37 条（C13 为 known_fail → 分母 36 + 5 = 41）
  - `openspec/roadmap/README.md`：`| 评测 | 42 条护栏 41/41 |`、
    `> 41/41 不含 C13`、flaky 段补 C44 的成因

## 6. 明确未做（不是遗漏）

- [x] 6.1 **未新增图节点**（仍 18 个）。复用 `plan_analysis`——
  它的 invariant「不调用 LLM」对第三条分支同样成立
- [x] 6.2 **未改 `dimension.yaml` 的大区/省区声明**。它仍写着
  `WHERE o.level = 2`（实测恒返回 0 行），本次只在 builder 里用正确写法，
  声明与实现的偏差已于 `analysis-contribution` 记为待升级项
- [x] 6.3 **未做「分组维度比辖域更粗」的上调逻辑**。试过一版，前提是错的
  （把「业务范围」当成「权限辖域」，而 `inject_scope` 走的是
  `resolve_scope.store_ids`）。已回滚，真裂缝记在 5.1 ③
- [x] 6.4 **未做「按城市点名」的解析层改造**。实测不需要——
  `resolve_org` 已能识别城市名（25/25 交集）
- [x] 6.5 **未做涨幅/低销双向离群**。当前数据 max z=2.98、min z=-1.40，
  负向做不出样本；`组内百分位` 列已输出，作为观察低销端的替代手段
