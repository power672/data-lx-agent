# Tasks

- [x] 1.1 实查 dw：`information_schema.COLUMNS` 核对 8 张表的物理列，确认 `fact_order_line.category_l1` / `dws_store_cate_day.category_l1` 是真冗余列
- [x] 1.2 实查取值：`dim_org` level 1~4（总部 1 / 大区 5 / 省区 15 / 城市 25）、`dim_store.city` 去重 25、`dim_channel.channel_type` 2、`dim_product.category_l1` 9
- [x] 2.1 新建 `conf/dimension.yaml`：6 条声明（门店 / 城市 / 大区 / 省区 / 一级品类 / 渠道类型）
- [x] 2.2 `metric_overrides` 留空并写明理由（无指标只能切部分维度，事实已由 `fact_key`/`redundant` 表达）
- [x] 3.1 新建 `app/agent/dimension_map.py`：`load_dimensions()` 带 `lru_cache`（沿用 `fanout_guard.load_grain` 模式）
- [x] 3.2 `dimensions_for(metric) -> list[dict]`，未命中 override 返回全量、返回副本
- [x] 3.3 `_join_hint()` 三种写法：冗余列直用 / 一跳 / 两跳（经 `dim_store.org_id`）
- [x] 3.4 `_join_hint()` 对「表不在 `fact_key`」显式返回**不可切**，不兜底成 `table.<dim_key>`
- [x] 3.5 `dimension_section()` 拼【可切维度】段，含 `dim_filter`（大区/省区靠 level 区分）
- [x] 4.1 `validate_dimensions()` 逐条核对 `dim_table`/`dim_key`/`value_column`/`label_column`/`dim_filter`/`fact_key`/`redundant`/`bridge` 全部列
- [x] 4.2 任一不存在即 `raise DimensionDeclarationError`，**一次列全部缺失项**，不给「警告后继续」
- [x] 4.3 表不存在时计入缺失清单（不让一条错表名掩盖其余问题），`_suggest()` 给候选（子串 + difflib 相似度）
- [x] 4.4 `meta_knowledge_service.build()` 第 0 步调用校验，早于 `truncate_all`
- [x] 5.1 `build_scope_hint` 加可选参数 `metric_infos` / `table_infos`，缺省 None 时行为不变
- [x] 5.2 `add_extra_context` 传入 `state["metric_infos"]` / `state["table_infos"]`
- [x] 6.1 `graph-manifest.yaml` 的 `add_extra_context.reads` 补 `metric_infos` / `table_infos`
- [x] 7.1 新建 `tests/test_dimension_map.py`（7 条）
- [x] 7.2 新建 `tests/test_dimension_validation.py`（2 条，用临时 yaml + 桩 repo，不改真文件）
- [x] 8.1 修 `meta_config_chain.yaml`：`dim_org` 的「五层」→ 4 层（含 level 分布），`org_type` 去掉「门店」
- [x] 9.1 全量单测 195 → 204 不退化
- [x] 9.2 构造错误声明实跑，确认 `raise` 原文列出全部缺失项
- [x] 9.3 全量评测 37/37 PASS（`eval/results/20261219-124508.json`，2026-12-19 12:45；chain 32/32 · scope 5/5；无 flaky 条目）
- [x] 9.4 【可切维度】段确认真实进 `scope_hint`（原文见下）

### 9.3 全量评测证据

`[GATE] PASS 37/37`，`总准确率（不含 known_fail） 37/37 = 100.0%`，
`chain 32/32 (100%)` · `scope 5/5 (100%)`；
`known_fail 1/1`（C13，只记录不计入分母，本次 PASS）；
无 flaky 条目（flaky 段未输出即 0 条）；耗时 P50 20.0s / P90 42.4s。
JSON：`eval/results/20261219-124508.json`。

同次跑里 C40（周期对比）单条也 PASS：
`期望 -67.05 实际 -67.05`，日志有「对比窗口可测：2026-11」——
证明第 1 步的闸门在新代码下仍按预期放行。

### 9.4 【可切维度】进 prompt 的原文

问题「长沙各门店 2026 年 11 月销售额排名前三」，召回表
`['dim_store', 'ads_store_month']`，`_fact_table_hint` 正确挑中
`ads_store_month`，故给出的是一跳/两跳的**具体**写法而非通用兜底：

```
【可切维度】
下列维度均已声明并校验过物理列，可直接用于 GROUP BY。问句要求「按 X 看」时，X 必须落在这里列出的维度上；不在清单里的维度不要自行编造列名。
- 门店（展示用 dim_store.store_name）：一跳：ads_store_month.store_id = dim_store.store_id；GROUP BY dim_store.store_id
- 城市：一跳：ads_store_month.store_id = dim_store.store_id；GROUP BY dim_store.city
- 大区：两跳：ads_store_month.store_id = dim_store.store_id AND dim_store.org_id = dim_org.org_id；GROUP BY dim_org.org_name（先 WHERE dim_org.level = 2）
- 省区：两跳：ads_store_month.store_id = dim_store.store_id AND dim_store.org_id = dim_org.org_id；GROUP BY dim_org.org_name（先 WHERE dim_org.level = 3）
- 一级品类：**ads_store_month 不可切此维度**（该表没有此维度的键列）
- 渠道类型：**ads_store_month 不可切此维度**（该表没有此维度的键列）
```

取证方式：单跑一次图后读 `graph.aget_state()` 的 `scope_hint`。
**不是靠日志**——`add_extra_context` 只打印「scope_hint 是否为空 False」，不含内容。
取证用的临时探针脚本已删除，不入库。

> 已观察到但**本次不改**：`ads_store_month` 这类只做「门店×月」的汇总表，
> 6 条维度里有 2 条显示「不可切」，提示词显得啰嗦。当前不影响正确性
> （模型没被带偏，37/37 全过）。若后续出现「模型被不可切行分散注意力」
> 的迹象，再改为只列可切维度。


## 注意

- **声明是手写的，所以核心是校验**。`validate_sql` 的 AST 守卫不查列名，
  扇出检测不看列存在性，只有 `EXPLAIN` 才抛 `Unknown column` 并浪费三轮重试。
  构建期炸一次，胜过运行期每问一次错一次。
- **校验放在 `build()` 最前面**：`truncate_all` 会清空 4 张 meta 表，
  放后面校验就等于「先毁库再报错」。
- **`_join_hint` 不许兜底**。兜底会把「该表切不了此维度」这个事实约束
  伪装成一条看起来合法的 JOIN——实跑抓到过两例：
  `dws_store_day.product_id`（该列不存在）、
  `fact_order.channel_id = fact_order.channel_id`（自连接）。
- **`dim_store.status` 枚举不符不修**：配置 `open/closed`，实际只有「营业」。
  不影响维度声明，记进 `roadmap/11` 待升级项。
- **`metric_overrides` 为空是有意的**，不是漏做裁剪。理由见 proposal「What Does Not Change」。
- 单测数 195 → 204（本变更新增 9 条）；全量评测 38 条 / 37/37 不退化。
- **验收证据在归档前补齐**。这是第 3 次面临同一类问题（前两次见
  `roadmap/16` §五 的两条口径说明），但前两次都是**归档后**才发现
  tasks 写的是实现前的口径、被归档件带走。本次趁还在 `changes/` 下先补，
  所以 **不必再往 `roadmap/16` §五 记第 3 条**——问题在第 1 次被拦下，
  就不构成「观测 3 次」的计数。
