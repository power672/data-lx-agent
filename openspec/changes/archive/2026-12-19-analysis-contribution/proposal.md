# Proposal

## Why

M4（多维度算子）的第 1 步做完了「可比较性判定 + 对比窗口注入」，第 2 步做完了
「维度声明 + 构建期校验」。第 3 步要让系统真的**用**这两样东西算一次分析。

用户要的东西是一张表，不是一句话：

> 「11 月比 12 月少了 2147 万，是哪些门店拉下来的？」
>
> 门店 | 11月 | 12月 | 差值 | 占总差比例
> 成都万达广场店 | 794,042.94 | 265,003.64 | -529,039.30 | 2.46%

这张表有三个约束，**模型写不出来**：

1. **分子与分母必须同源**。占比 = 某店差值 ÷ 总差值，而总差必须由同一张表、
   同一口径算出。模型写这类「多列自洽」的 SQL 时最常见的错是分母换口径
   （分母用全时段、分子用两窗口），结果是**每行都对、整体荒谬**——
   占比加起来 300% 也不报错，只有人眼看结果才发现。
2. **零行必须显示 0 而不是 NULL**。前端 `analyzeResult()`
   （`frontend/src/lib/chartMapping.ts:55-56`）用**第一行**的值判断列是不是
   数值列，`isNumeric(null)` 为假 → 该列被当成维度列 → 整张表落成 chart
   而不是 table。这不是"数据难看"，是**视图类型错了**。
3. **差值列的运算符优先级是致命点**。见下方 Risks 第 1 条——这是本次
   实跑抓到的真缺陷，占比算出 2,047,489%。

结论：**这条 SQL 由固定模板生成，不让模型写。** `plan_analysis` 节点命中
贡献度意图后直接产出 SQL，`generate_sql` 不进图。

## What Changes

- `app/agent/state.py`：加一个字段 `analysis_intent: Optional[str]`
  （`None | 'contribution'`）。不复用现有 4 个候选字段——它们都有既定语义
  （`clarify` 是反问文案、`dropped_metrics` 是剔除清单、`blocked_reason` /
  `rejected_reason` 是拦截原因），塞进去会让读 state 的人误解。
- 新建 `app/agent/nodes/plan_analysis.py`：
  - `_hit_change_intent(query)`：两组词都要命中——**受影响对象**
    （哪些/哪个/谁/那几家）+ **变化方向**（拉下来/贡献/掉得最多/涨得最多）。
    只命中后者（「哪个品类掉得最多」）不误判；只命中前者
    （「哪些门店销售额最高」）是描述性统计，也不是贡献度。
  - `_match_dimension(query)`：从问句认出 `dimension.yaml` 已声明的维度名
    （门店/城市/大区/省区）。**声明里没有的一律不认**——宁可退回模型，
    也不编一个。
  - `_dim_params(dim_name)`：维度名 → 四个占位符。门店/城市走 `dim_store`
    一跳；大区/省区走**两跳 + path 前缀**（原因见下）。
  - `build_contribution_sql(dim_name, base_key, cmp_key, top_n)`：固定模板，
    恒 5 列（维度 | 对比期 | 当期 | 差值 | 占总差比例）。
  - `plan_analysis(state, runtime)`：三条命中条件同时满足才写入
    `{"analysis_intent": "contribution", "sql": sql}`，否则 `return {}`。
- `app/agent/graph.py`（5 处）：加节点、加边、
  `route_after_plan_analysis` 条件路由、docstring 流程图、节点数 17 → 18。
- `app/agent/graph-manifest.yaml`：新增 `plan_analysis` 节点块，
  reads/writes/invariants 写全。
- 新增 `tests/test_plan_analysis.py`（7 条）。
- 新增评测用例 **C41**（`judge: result_set`）。

## What Does Not Change

- **不改 `generate_sql`**。加节点而不是在里面加分支，理由：
  `graph-manifest.yaml:91-92` 给 `generate_sql` 的 invariant 写的是
  「调用 LLM」。若在内部加分支，这条 invariant **在贡献度路径上就是假的**；
  而 `check_graph_manifest`（`:29-43`）只比节点名集合，**不校验 invariants**，
  改了也没人守。加节点 → manifest 说真话，路由由边表达，一眼看得见。
- **不改前端**。贡献度表是 1 维 + 4 度量，`analyzeResult()`
  （`chartMapping.ts:69-70`）的 f 分支自然落 `type: 'table'`。
- **不新增评测判据**。9 类判据里只有 `result_set` 能验「5 列都在 + Top10 是
  那 10 家 + 每行 4 个数对得上」，其余都会丢列（见 tasks 4.1）。
- **不改 `dimension.yaml`**。本次实跑发现大区/省区的声明是错的（见 Risks 第 2 条），
  但那是**声明文件的事**，改它在 `plan_analysis` 里夹带会混淆两个变更的边界。
  本变更在 `plan_analysis.py` 里绕开，另记 `roadmap/11` 待升级项。
- **不做品类/渠道维度**。当前只支持 `ads_store_month`（200 行、口径最干净、
  无需区间）。品类要走 `fact_order_line`（543 万行 + `date_id` 区间 +
  冗余列 `category_l1`），是**整套换事实表**，不是加参数。
- **不做非月粒度**。`ads_store_month` 只有 `month_key`，周/年键映射不上去。
  `_month_key_of()` 返回 None → 不命中 → 退回模型，而不是硬拼一个恒假的
  `month_key='2026-W49'`。

## Risks

### 1. 模板绕过 LLM，也绕过了自动纠错（最需要盯）

模板生成的 SQL 有三种错误是**自动检查抓不到的**：

- **语法合法，语义错**。本次实跑抓到：`ROUND({v_base} - {v_cmp} / NULLIF(...))`，
  因为 `v_base`/`v_cmp` 自带外层括号，实际展开成 `(X) - (Y) / NULLIF(...)`
  ——除法先算，占比变成「当期 − 每元占比」，实测算出 **2,047,489%**
  （正确值 2.46%）。
- **`EXPLAIN` 通过**。SQL 完全合法，MySQL 不报任何错。
- **静态守卫与扇出检测都不报**。`validate_sql` 的 AST 守卫查语法/只读/笛卡尔积，
  扇出检测看 `grain.yaml` 声明的聚合粒度——都不看运算符优先级。

只有「真跑一次、人眼看占比」才发现。修法：`diff_expr = f"({v_base}) - ({v_cmp})"`
再包一层 `diff = f"({diff_expr})"`，并加单测
`test_sql_percentage_parenthesized` 钉住这个括号。

**这是本变更最大的长期风险**：模板不调用模型、不重试、没有 `correct_sql`
兜底，一次写错就是永久错。缓解手段只有一个——每条模板路径都要有
一条实跑用例（C41 就是这个作用）。

### 2. `dimension.yaml` 的大区/省区声明是错的（本次绕开，未修）

声明写「`JOIN dim_store → dim_org` 再 `WHERE o.level = 2`」。实查
`dim_store.org_id` 指向的 **100 个节点全部是 level=4（城市）**，
`WHERE o.level = 2` 恒返回 0 行——按声明写就是空表。

正确写法是两跳 + path 前缀：

    JOIN dim_org c   ON s.org_id = c.org_id          -- c = 城市节点（level 4）
    JOIN dim_org anc ON anc.level = 2 AND c.path LIKE CONCAT(anc.path, '%')

本次在 `_dim_params()` 里这么写，验证得华东 37.24% / 华南 22.36%，
合计 99.99%；省区得广东 18.68% / 浙江 12.08%。
**声明文件未改**，记进 `roadmap/11` 待升级项，下次单独处理。

### 3. 命中条件是关键词匹配，会有漏判与误判

`_OBJECT_WORDS` / `_CHANGE_WORDS` 是硬编码词组。「哪些店拖后腿了」不含
「拉下来」但语义相同 → 漏判 → 退回模型（**退化到常规链路，不会出错**，
只是慢一点）。反过来，「哪些门店销售额最高」两个词都不全中 → 不误判。
真正的误判风险在「哪些门店贡献最大」——它是贡献度但**方向相反**
（问增量的，不是问减量的），当前会命中并按差值降序给出**跌得最多**的店，
与用户预期相反。

缓解：`ORDER BY 差值 ASC` 是模板硬约定（「谁拉下来的」= 跌得最多），
问「涨得最多」时结果顺序是反的。**这是已知缺陷，本次不修**——它需要在
命中条件里区分变化方向，属下一步。当前至少做到：`_CHANGE_WORDS` 里同时列了
「涨得最多/涨最多/增长最多/上升最多」，命中后给出的表**数据是对的**
（两窗值、差值、占比都对），只是排序方向按模板固定为升序。

### 4. Top N 的语义

`LIMIT 10` 写死在模板里，占比合计 19.61%（不是 100%）。这是**正确**的：
问的是「哪几家拉下来的」，Top10 是这个问法的定义。但用户若问「总共少了多少」，
本模板答不了——那要走 `exact` 判据的单值路径。
