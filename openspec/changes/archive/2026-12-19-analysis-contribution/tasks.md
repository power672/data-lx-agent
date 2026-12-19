# Tasks

- [x] 1.1 实查 `ads_store_month`：200 行（100 店 × 2 月），唯一列 `month_key` / `store_id` / `gmv`，月粒度汇总、无扇出风险
- [x] 1.2 实查分母量级：`SUM(gmv)` 2026-11 = 32,022,622.69 / 2026-12 = 10,551,380.55，总差 = **-21,471,242.14**（与问句里「少了 2147 万」一致）
- [x] 1.3 实查 `dim_store.org_id` 的 100 个节点**全部是 level=4（城市）**，`WHERE o.level=2` 恒返回 0 行
- [x] 2.1 `state.py` 加 `analysis_intent: Optional[str]`（`None | 'contribution'`），不复用既有 4 个字段
- [x] 3.1 新建 `app/agent/nodes/plan_analysis.py`
- [x] 3.2 `_hit_change_intent()`：受影响对象 + 变化方向两组词都要命中
- [x] 3.3 `_match_dimension()`：只认 `dimension.yaml` 已声明的维度名，未声明的一律不认
- [x] 3.4 `_dim_params()`：门店/城市走 `dim_store` 一跳
- [x] 3.5 `_dim_params()`：大区/省区走两跳 + `path LIKE CONCAT(anc.path, '%')`（`level` 过滤恒 0 行）
- [x] 3.6 `build_contribution_sql()`：恒 5 列（维度 | 对比期 | 当期 | 差值 | 占总差比例）
- [x] 3.7 坑①：分母用**同表标量子查询**，不用 `SUM(...) OVER ()`（窗函数不能与同层 GROUP BY 共存）
- [x] 3.8 坑②：两个窗口都包 `IFNULL(..., 0)`（`analyzeResult()` 用第一行判列类型，NULL 会把数值列判成维度列）
- [x] 3.9 坑③：`JOIN dim_store` 省不掉（汇总表只有 `store_id`，展示要 `store_name`）
- [x] 3.10 差值整体括起来：`diff_expr = f"({v_base}) - ({v_cmp})"` 再包一层（见 5.3）
- [x] 3.11 `_month_key_of()`：非月粒度返回 None → 不命中 → 退回模型，不硬拼恒假键
- [x] 3.12 `plan_analysis()` 三条命中条件缺一即 `return {}`，不写 state
- [x] 4.1 `graph.py`：import + `add_node("plan_analysis", ...)`
- [x] 4.2 `graph.py`：`add_edge("resolve_time", "plan_analysis")`
- [x] 4.3 `graph.py`：`route_after_plan_analysis` —— 命中去 `inject_scope`，**不是** `validate_sql`
- [x] 4.4 `graph.py`：docstring 流程图与节点数（17 → 18）
- [x] 4.5 `graph-manifest.yaml`：新增 `plan_analysis` 节点块（reads / writes / invariants）
- [x] 5.1 新建 `tests/test_plan_analysis.py`（7 条）
- [x] 5.2 `test_sql_has_ifnull_on_both_windows`：断言两个窗口都包了 IFNULL
- [x] 5.3 `test_sql_percentage_parenthesized`：**守缺陷**，断言 `)) - (IFNULL` 存在（差值整体成组）
- [x] 5.4 `test_sql_denominator_is_subquery_not_window_function`：断言无 `OVER (`
- [x] 5.5 `test_sql_joins_dim_store_for_label`：断言有 `JOIN dim_store`
- [x] 5.6 `test_contribution_intent_hits_and_builds_sql` / `test_no_compare_window_does_not_hit` / `test_plain_aggregation_does_not_hit`
- [x] 6.1 `eval/cases_chain.yaml` 加 C41（`judge: result_set`，`as_of: "20261208"`）
- [x] 6.2 gold 与模板取**同样的 Top 10**（都 `ORDER BY 差值 ASC LIMIT 10`），否则多重集比对因集合不同失败
- [x] 7.1 全量单测 204 → **211**（+7 条）不退化
- [x] 7.2 单跑 C41 PASS：`10 行完全匹配（多重集）`，0.14s
- [x] 7.3 全量评测 **38/38 PASS**（`eval/results/20261219-150928.json`，2026-12-19 15:09；chain 33/33 · scope 5/5；`[GATE] PASS 38/38`）
- [x] 7.4 实跑验证「走模板不是 LLM」：日志只有 `plan_analysis`，无 `generate_sql`
- [x] 7.5 实跑验证占比合计 19.61%（< 100% 正确，Top10 只占部分）
- [x] 7.6 实跑验证 `inject_scope` 注入 3 处（100 家门店）
- [x] 8.1 排序方向按用词分组：上行 `DESC` / 下行 `ASC` / 无方向词默认 `ASC`（`_order_direction()`）
- [x] 8.2 `conf/dimension.yaml` 的大区/省区两条标注「⚠️ 未实现，不要直接使用本条的 dim_filter」
- [x] 8.3 补 3 条单测：`test_up_words_order_desc` / `test_down_words_order_asc` / `test_neutral_words_default_asc`
- [x] 全量评测 38/38 PASS（`eval/results/20261219-150928.json`；C06 首轮 flaky、复跑通过）
- [x] 占比列括号缺陷已修并加单测钉住（修前 2,047,489%，修后 2.46%）

### 8.1 排序方向：为什么「贡献最大」不判方向

改动前 `_CHANGE_WORDS` 一组词、一律 `ORDER BY 差值 ASC`，于是问「哪些门店涨得最多」
命中的是第一行**跌得最多**的店——数据全对、顺序全反，且不报错。

改后分三组，**方向只影响 ORDER BY，不影响是否命中**：

| 词 | 方向 | 例 |
|---|---|---|
| `_UP_WORDS`（涨得最多/增长最多/上升最多/拉高/增加最多） | `DESC` | 先列涨得最多的 |
| `_DOWN_WORDS`（拉下来/拉低/拖累/下滑/减少最多/掉得最多/跌得最多/降得最多） | `ASC` | 先列跌得最多的 |
| `_NEUTRAL_WORDS`（贡献最大/贡献度/贡献） | 默认 `ASC` | 见下 |

**「贡献最大」不判方向是有意为之。** 它在「总量下降」语境下等价于「拉下来最多」
（负差值里最负的 = ASC 第一行），在「总量上升」语境下等价于「涨得最多」
（DESC 第一行）。方向完全取决于总量往哪走，而 `plan_analysis` **看不到总量**
（那要先跑一次聚合；为排序方向多查一次库不值当，且总量为零时方向更无从谈起）。
判不出就默认 `ASC`，并把差值符号留在结果里让用户自己看——这比猜错方向诚实：
猜错的话第一行是反的，且没有任何提示。

单测 `test_neutral_words_default_asc` 的 docstring 里写明了这是有意为之，
并说明「若改成 DESC 或改成猜总量，它就变成一条会给出反面结论的静默错误」。

### 8.2 `dimension.yaml` 大区/省区：声明保留但标注未实现

两条的 `dim_filter`（`level: 2` / `level: 3`）在现有数据上**恒为假**——
`dim_store.org_id` 的 100 个节点全部指向 level=4（城市），过滤后 0 行。

不删除条目（已登记、且 `fact_key`/`bridge` 是对的），只在 `note` 顶部加
「⚠️ 未实现 / 不要直接使用本条的 dim_filter」的说明；代码侧由
`plan_analysis._dim_params()` 内部用两跳 + path 前缀绕过。

已验证 `note` **不进 prompt**：`dimension_section('销售额', 'ads_store_month')`
的输出里没有「未实现」字样，长度仍为 651 字符（与改前一致）。
`load_dimensions()` 仍返回 6 条，`test_dimension_map.py` + `test_dimension_validation.py`
9 条全 PASS。

### 7.3 全量评测证据

第一次全量（`20261219-145551.json`）是 **37/38**，唯一失败项是 **C06**
（「火星一号店 2026 年 11 月销售额」→ 生成
`COALESCE(SUM(a.gmv), 0)`，把「店不存在」兜成 0）。
**它不是本变更引入的回归**，两条依据：

1. **不走新链路**。C06 问句「火星一号店 2026 年 11 月销售额」：
   `_hit_change_intent` = False（无贡献类词）、`_match_dimension` = None、
   `parse_time` 的 `compare_with` = None（单窗口）。三条命中条件一条都不满足，
   `plan_analysis` 直接 `return {}`，图照原路走 `extract_keywords → generate_sql`。
2. **是已登记的老缺陷**。`cases_chain.yaml:603` 早就写着「C06（火星一号店）
   五轮挂一轮（4/5），实测 r4 生成 `COALESCE(SUM(gmv), 0)`」，同一缺陷
   也是 C35 的成因，已列在 `roadmap/11` 待升级项「查无实体的 0 与 NULL 混淆」行。

单跑 C06 → PASS（「实际为空」）。第二次全量（`20261219-150928.json`）→ **38/38 PASS**，
C06 也过。故 C06 计为 **flaky**（约 4/5），已同步进 `AGENTS.md`、`README.md`、
`roadmap/README.md` 的 flaky 清单（3 条 → 4 条）。

> **为什么不把它改 known_fail**：known_fail 是「已知且不打算修」的标记，
> 而这条是真信号（同一缺陷三次复现），改成 known_fail 等于把缺陷从门禁里摘出去。
> 门禁 `passed != total` 直接 FAIL 是对的——它逼着人看一眼到底是哪个挂的。

### 5.3 运算符优先级缺陷的实测证据

修前模板展开成 `(X) - (Y) / NULLIF(...) * 100`（除法先算），实跑占比得
**2,047,489%**（正确 2.46%）。修后重跑：2.46% / 2.34% / 2.16%，
Top10 合计 19.61%，与 gold 逐行一致。

这类错误 SQL 合法、`EXPLAIN` 通过、静态守卫与扇出检测都不报，
只有真跑一次看占比才发现。故加单测钉住括号形态。

### 7.3 走模板的证据（日志原文）

```
plan_analysis:plan_analysis:238 - plan_analysis：命中贡献度意图，维度=门店，
  窗口=2026-12 vs 2026-11，SQL 由固定模板生成（未调用 LLM）
inject_scope:inject_scope:149 - inject_scope：注入 3 处（stores=100，形式=字面量）
validate_sql:validate_sql:85 - SQL 验证正确：...
execute_sql:execute_sql:84 - 执行 SQL 结果：[{'维度': '成都万达广场店', ...}]
```

stage 帧顺序（13 帧）：`解析数据辖域` → `辖域解析完成（100 家门店）` →
`识别组织范围` → `未识别组织范围` → `识别时间范围` →
`识别对比窗口：2026-11` → **`贡献度分析：按门店分解`** → `注入数据辖域` →
`辖域注入完成（100 家门店）` → `校验SQL合法性` → `执行SQL并返回结果`。

全链路**没有** `generate_sql` 的 stage 帧，也没有 `correct_sql`。

### 7.4 / 7.5 result 帧原文（前 3 行）

```json
[
  {"维度": "成都万达广场店", "对比期": "794042.94", "当期": "265003.64",
   "差值": "-529039.30", "占总差比例": "2.46"},
  {"维度": "武汉解放路店", "对比期": "742359.54", "当期": "240366.37",
   "差值": "-501993.17", "占总差比例": "2.34"},
  {"维度": "温州步行街店", "对比期": "690737.45", "当期": "227588.20",
   "差值": "-463149.25", "占总差比例": "2.16"}
]
```

10 行；列顺序 `['维度', '对比期', '当期', '差值', '占总差比例']`；
占比合计 **19.61%**；占比列 **全非空**（10 行都不是 null，坑② 生效）。

`inject_scope` 注入了 3 处：主查询 `WHERE a.store_id IN (...)`，
以及**分母两个子查询各自的 `x.store_id IN (...)`**——分母同源在此得到验证：
不注入分母就等于跨辖域算总差，占比会失真。
