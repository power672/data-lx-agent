# 表保护：让指标口径点名的表不被剪掉（metric-aware-table-protection）

## Why

`strip-volatile-numbers` 的重测（2026-12-28）暴露了一个此前一直被掩盖的缺陷：
**C26（坪效）在 26 轮里 24 轮是错误的**，根因不在 prompt，在 `filter_table`。

四条实证，逐条可查：

1. **它的 prompt 只有「用户问题 + 候选表」，从未传 `metric_infos`。**
   `git log -S metric_infos -- app/agent/nodes/filter_table.py` 输出为空——
   这个节点从建立起就没读过指标信息，尽管 `state["metric_infos"]` 一直就在那里。

2. **26 轮实测，它每轮都输出 `['ads_store_month', 'dim_store']`，
   从未保留 `dws_store_day`。**（`_full_eval.log` / `_c26_10.log` / `_order_test.log`
   三份日志里 C26 共 19 轮，加 C27 的 7 轮，逐轮核对无一例外。）

3. **而 `sales_per_sqm` 的 formula 是**
   `SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)/(SELECT SUM(area_sqm) FROM dw.dim_store)`
   —— 它的分子和分母**都点名 `dws_store_day`**。

4. **且 `ads_store_month` 没有 `date_id` 列**（只有 `store_id` / `month_key` /
   `gmv` / `orders` / `customers`）。LLM 留下的那两张表里，「天数」这个分母
   **无列可算**。

于是模型只有两条路：

- **不算天数**：`SUM(a.gmv) / SUM(s.area_sqm)` = **2369.24**，恰好是
  `107.6926 × 22`——丢的是 22 天这个因子。全量 r0/r1 就是这条。
- **违抗表清单**：自己写 `FROM dws_store_day`，那是唯一正确路径。单跑 10/10 都是这条。

**结论：C26 此前的全绿靠模型违抗表清单；24/26 轮错误才是真实能力。**

这个判据来自「越界」的统计，不是推测：26 轮里 **24 轮的 SQL 都用了「可用表清单
之外」的表**。也就是说表剪裁在很多用例上一直在「被绕过」，只是碰巧没出错。
C26 是唯一一个「绕不过去就必然错」的用例，于是它成了第一个暴露的。

## What Changes

### 一、`filter_table` 加确定性表保护

规则一句话：**只要某张表被某个候选指标的 `relevant_columns` 引用，就不得被剪掉。**

- 保护来源：`state["metric_infos"][*]["relevant_columns"]`，元素形如
  `dws_store_day.date_id`。取**倒数第二段**作表名——口径里出现过
  `dw.dim_store` 这种带 schema 前缀的三段写法，取第一段会得到 `dw`。
- 两条补回规则：
  1. **整表恢复**：受保护的表被整个剪掉 → 用召回时的原貌加回
     （列已经过 `merge_retrieved_info` 的可见性过滤，加回是安全的）
  2. **补列**：表还在但 `relevant_columns` 点名的列被剪了 → 只补这些列，
     不从原貌整列恢复（避免把 LLM 主动排除的噪音列带回来）
- 实现前置条件：LLM 过滤是**原地** `remove`，所以过滤前必须深拷贝原貌，
  否则表被剪掉后连恢复的原料都没了。

### 二、`filter_table` 的 prompt 也看到口径依赖

既然这个节点从未见过 `metric_infos`，也应该让它看见——但不是让它做判断，
是让它知道「这些表不能剪」。新增 `{metric_columns}` 变量与第 4 条要求。

**提示词是辅助，表保护是兜底。** 两者都要，但兜底那个必须是确定性的：
模型可以忽略措辞，不能忽略 `apply_table_protection`。

### 为什么放在 (a) 节点内部，而不是新开 `protect_tables` 节点

选 (a)，理由不是「省事」，是**语义归属**：

- 它只读 `table_infos` + `metric_infos`、只写 `table_infos`，与 LLM 过滤是
  **同一个职责**（「决定哪些表进 prompt」）的前后两半。拆成两个节点，
  等于把「过滤」这个动作的定义切成两份，读图的人要多跳一次才能拼出全貌。
- 新节点会让图从 18 变 19，连带 `graph-manifest.yaml`、探针、多处文档数字同步。
  这些同步成本换来的只是多一个节点名，没有多一个语义边界。
- (a) 唯一的不干净之处：函数变长了（LLM 调用 + 保护两段）。已用两个纯函数
  （`protected_tables_from_metrics` / `apply_table_protection`）拆出，节点函数
  只负责编排，可单测的都在纯函数里。

### 三、一个必须写明的边界：保护用的是「召回后、权限过滤前」的指标

`filter_table` 与 `filter_metric` 在图上**并行**（`merge_retrieved_info` 同时
连向两者），所以 `filter_table` 读到的 `state["metric_infos"]` 是召回全集，
而 `filter_metric` 的可见性剔除还没发生。

这意味着：**一个用户无权看的指标，它的 `relevant_columns` 仍会保护表。**

这不是越权。理由有两条，都可验证：

1. **保护只影响「哪些表进 prompt」，不影响「哪些数据能出结果」。**
   真正的越权防线是 `merge_retrieved_info` 的 M1b-2（不可见列剔除）
   与 `validate_sql`。表名进 prompt 不构成数据泄露。
2. **补列只能补回已召回到的列**（`original_by_name` 是可见性过滤后的快照）。
   `relevant_columns` 里若有不可见列，它在召回后已被剔除，这里**补不到**。

代价是：无权用户可能看到 SQL 引用了某张他看不到的表——但他拿不到数据。
若将来要把「无权指标也不保护」做实，正确做法是让保护读 `filter_metric` 的
输出，那需要改图（把 `filter_metric` 移到 `filter_table` 之前），属另一次变更。

### 四、不改的东西（本变更的边界）

- **不改图节点数**（18 → 18），`graph-manifest.yaml` 零改动
- **不改 gold_sql**：改判据等于改题目
- **不改 `validate_sql`**：七项检查一项不动
- **不改 `merge_retrieved_info` 的可见性过滤**：保护只在「已召回到」的范围内
  补回，召回到不了的表只记日志（`missing_tables`），不凭空造表——
  否则会绕过 M1b-2 的越权防线

## 与既有约束的关系

- **不违反「唯一来源」**：保护依据是 `relevant_columns`，本就是 meta 里的字段，
  没有新增第二份表清单。
- **不违反权限边界**：整表恢复用的是 `merge_retrieved_info` 过滤后的快照，
  不可见列进不来。补列同理——`relevant_columns` 里若有不可见列，
  它在召回后已被剔除，这里补不到，也不会去补。
- **与 `metric-formula-to-agent` 的关系**：那个变更让 formula 到达了
  `generate_sql`，但没让「formula 依赖的表」到达 `filter_table`。
  本变更补的是这条链路的**上游缺口**。

## 验收（可证伪）

两条都要：

1. **确定性验证**：构造 `filter_table` 只返回 `['ads_store_month']` 的桩，
   跑 `sales_per_sqm` 路径 → 最终 `table_infos` 必须含 `dws_store_day`。
   这条不依赖模型，桩说了算。
2. **真实重测**：C26 跑 5 次，逐次记录「最终表清单 / 分母形态 / passed」。
   **目标：5/5 都保留 `dws_store_day`，且分母用 `COUNT`。**
3. **C27 回归**：跑 5 次，确认 `strip-volatile-numbers` 的效果没被破坏。

## 实测结果（含一条必须如实说明的观察）

**验收 1（桩）**：通过，11 条单测覆盖（整表恢复 / 补列 / 不重复 / 不干预 /
召回到不了 / 三段落表名 / 纯表名引用 / 口径进 prompt）。

**验收 2（C26 × 5）**：5/5 PASS，全部 `COUNT(DISTINCT d.date_id)`，零字面量。

**验收 3（C27 × 5）**：5/5 PASS，全部 `COUNT`，结果与改动前逐位一致（回归无影响）。

**全量评测 `--runs 3`**：Gate1 **7/7**、Gate2 **34/34**、全绿率 **32/34（94%）**、
`exit 0`。C26 **3/3**。对比改动前：Gate2 33/34 → **34/34**，全绿率 31/34 → **32/34**。

### ⚠️ 但实测里表保护**一次都没触发**（全量 + 单跑 + 回归共 23 轮，`表保护：` 日志 0 条）

必须说清楚：**这 23 轮 C26 全对，功劳主要在 prompt，不在兜底。**

原因是 prompt 第 4 条（「口径依赖点名的表和字段必须保留」）已经让模型自己就
保留了 `dws_store_day`——LLM 过滤后的表清单直接就是
`['dws_store_day', 'dim_store']`，`apply_table_protection` 无事可做。

这**不代表兜底是多余的**，但也不该被当成已验证的生产路径：

- 它验证的是「模型这次听话了」，不是「模型永远听话」。26 轮历史数据说明
  同一个模型在同一份输入下会给出不同结果，所以「这次 23 轮都听话」不能外推。
- 兜底的有效性**只有桩验证那一条证据**。这是本变更最重要的一条局限：
  **兜底是保险，保险没理赔过，不等于保险没用，也不等于它能理赔。**

要真正验证兜底，需要一个「模型不听话」的稳定触发条件——目前只能靠桩。

## 与 `strip-volatile-numbers` 的接力关系

`strip-volatile-numbers` 删掉了可抄的数字，把一个「碰巧对」的用例变成
「稳定错」；本变更把「稳定错」变成「稳定对」。两件事必须一起看：
单独做前者会让 C26 从 5/5 掉到 1/3（实测过），单独做后者则会被 `22` 这个
可抄数字掩盖（抄 `/22` 在 11 月恰好对，永远不暴露表被剪的事实）。
