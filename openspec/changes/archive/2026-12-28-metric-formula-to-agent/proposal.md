# 让结构化口径到达模型（metric-formula-to-agent）

## Why

**一句话**：E3 摸底证明「粒度分母写死」在静态层抓不住——但摸底同时暴露了
一件更基本的事：**我们一直有结构化口径，模型却只看到散文。**

三条事实（2026-12-28 实测）：

1. **`validate_sql` 只读 `state["sql"]`**。`graph-manifest.yaml:116-121` 声明
   `reads: [sql]`，代码也只用它。没有指标、没有时间范围、没有真值。

2. **`metric_infos` 里连 `formula` 都没有。**
   `meta_knowledge_service._convert_metric_info_to_qdrant` 只拷了
   `id / name / description / relevant_columns / alias` 五个字段；
   MySQL `metric_info` 表里的 `formula`（`varchar(500) NULL`）
   **从未进入 Qdrant payload**。改造前实抓 payload 确认：
   ```
   dict_keys(['id', 'name', 'description', 'relevant_columns', 'alias'])
   ```
   而 `MetricInfoState` 也就没有这个字段，`generate_sql` 拼 prompt 时
   `yaml.dump(metric_infos)` 自然打不出来。

3. **于是模型的全部口径输入是 description 里的一段散文。**
   `sales_per_sqm` 的 description 有 267 字，其中就写着「共 22 天」；
   `store_daily_avg_gmv` 的 description 只有 122 字，没有任何天数信息。

**C26 与 C27 的差异正是这条事实的直接后果**：

- C26（对）的实际 SQL 是 `SUM(a.gmv) / 22 / (SELECT SUM(area_sqm) ...)`
  ——它把表换成了 `ads_store_month`，却把 description 里「共 22 天」
  原封不动搬了过来。**对的来源是抄到了数字。**
- C27（错）的实际 SQL 是 `... / COUNT(DISTINCT store_id) / 30`
  ——它的 description 里没数字可抄，模型自己发明了 `/30`。

同一个缺陷的两种形态，区别只是一个常数碰巧等于真值。

## What Changes

**只做一件事：让结构化 formula 到达模型。** 不写 AST 规则（E3 已取消），
不做模板编译（E4）。

### 一、payload 与 state（三处透传）

| 位置 | 改动 |
|---|---|
| `app/models/qdrant/metric_info_qdrant.py` | `MetricInfoQdrant` 加 `formula: NotRequired[str]` |
| `meta_knowledge_service._convert_metric_info_to_qdrant` | 有值则写入 `payload["formula"]`；空值**不写这个键** |
| `app/agent/state.py` | `MetricInfoState` 加 `formula: NotRequired[str]` |
| `merge_retrieved_info.convert_metric_info_from_qdrant_to_state` | `.get("formula")` 读，有值才写 |

**为什么 `NotRequired` 是必需的、不是风格选择**：这个键是后加的。任何
「改了代码但没重建知识库」的实例，Qdrant 里仍是旧 payload。若声明为必需，
`metric_info["formula"]` 会 KeyError，而这条读路径在每次问数的链路上——
一次忘重建就全站 500。`NotRequired` 让「无键」与「空值」都能走通。

**为什么空值不写 `None`**：写 `None` 会让下游拿到「有键但无值」，与「旧 payload
没这个键」成为两种不同的空状态，下游要处理两种。统一成「键不在」，
下游一处 `.get()` 判空即可。

### 二、重建知识库

```bash
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml
```

K1 幂等，可重复执行。重建后 17 个启用指标全部带上 formula。

### 三、`generate_sql` 的 prompt 加「口径」段

**现状**：指标以 `yaml.dump` 的一段 YAML 出现，formula 混在
`relevant_columns` / `alias` 里，读不出「这是公式」。

**改后**（`format_metric_infos`，一条指标三行）：

```
- store_daily_avg_gmv
说明：单店日均 GMV，口径 SUM(...)...，单位元，粒度日/月。
口径：SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.store_id)/COUNT(DISTINCT dws_store_day.date_id)
⚠️ 分母的「天数」必须用 COUNT(DISTINCT date_id)，不得写成 30 或 DAY(LAST_DAY(...))
```

两条**有条件的**渲染规则：

- **「⚠️ 天数」警告只在 formula 含 `COUNT(DISTINCT` 且含 `date`（不区分大小写）时加。**
  24 条里只有 2 条命中（`store_daily_avg_gmv` / `sales_per_sqm`）。
  若所有指标都挂一条，模型会把它当模板噪音开始忽略——**警告的价值在于它很少出现**。
  两条反例：AOV / 连带率 / 会员渗透率有 `COUNT(DISTINCT)` 但按订单/会员去重，不该挂；
  `ytd` 有 `date_id` 但没有 `COUNT(DISTINCT)`，也不该挂。
- **formula 缺失时不输出「口径：」那行**，不打印 `None`。

prompt 模板另加一条生成要求：

```
6. 指标有「口径」时，必须按该口径的分子分母结构计算；口径里的 COUNT(DISTINCT ...)
   不得替换成常数（如 30、22），也不得用 DAY(LAST_DAY(...)) 之类推算，分母要由数据算出
```

### 四、明确不做

- **不写 AST 规则**（E3 已取消）——摸底证明纯静态判据精确率上不去：
  「整数字面量作除数」在 C26（对）与 C27（错）上各命中一次，
  且漏掉历史上的 `*30` 与 `DAY(LAST_DAY(...))` 两种真实错法。
- **不做模板编译**（E4）。本变更的结论决定 E4 是否仍为「必须」。
- **不改 C26/C27 的 gold_sql**——改判据等于改题目，那会让「分母对不对」
  变成「能不能凑上新的标准答案」。
- **不删 description 里的 formula 文本**——见下「已知风险」。

## ⚠️ 已知风险（本变更自己引入的）

**19/24 条 description 里已经含有 formula 的自然语言原文。** 加了结构化
formula 之后，同一件事在 prompt 里有两份表述。**若两者不一致，模型会看到两个版本。**

实测（本变更落地时抽查 24 条）：

| 检查项 | 结果 |
|---|---|
| description 含 formula 原文且**逐字一致** | **22 / 24** |
| description 用简写或未写 SQL（`customer_count` / `store_month_rank`） | 2 / 24 |
| 两者**明显矛盾**（数值、列名、运算符不一致） | **0 / 24** |

22 条里 2 条有**格式差异但不矛盾**（`category_share` 的反引号、
`yoy` 的 `**可比日**` 加粗），语义完全一致。

**结论：当前无矛盾，但这是「现状恰好一致」而非「机制保证一致」。**
两份表述的同步靠人手改两处。风险清单：

- 改 formula 忘了改 description → 模型看到旧口径散文 + 新口径公式
- 改 description 里的天数（数据变了）忘了改 formula → 更隐蔽

**为什么不现在删 description 里的文本**：description 同时还承担
「这条指标是什么意思、和谁容易混」的语义（如 `customer_count` 里
「注意与『来客数』区分，量级约 100 倍」）。整段删会丢这层信息；
只删其中的公式片段又需要逐条改写 19 条 description。
**先并存观察**——若后续发现模型在两份表述间摇摆，再回来处理。

## 为什么落在 metric-governance 而不是新开基线

**按 `AGENTS.md`「新增基线前的四问」第 1 问：它没有自己的对外接口。**

| 改动点 | 是否产生可观测的外部行为 |
|---|---|
| Qdrant payload 加 `formula` 键 | 否——payload 只进 `metric_infos` 状态，不进响应体 |
| `MetricInfoState` / `MetricInfoQdrant` 加字段 | 否——图状态内部结构 |
| `format_metric_infos` 渲染「口径：」行 | 否——只喂给 `generate_sql` 的 prompt |

**HTTP 响应、SSE 帧、审计字段、退出码一个都不变。** 用户能看到的
`stage` / `sql` / `result` / `error` 四类帧的形状与内容全部照旧，
`sql` 的值会不同（模型生成的 SQL 变准），但那是**同一字段的不同取值**，
不是新增字段或新帧型 —— `sse-protocol` 管不到这一层。

按第 1 问的判据：「没有 → 拆成若干 `MODIFIED` 落进既有基线，不要新开。」
本变更落在 **`metric-governance`**（它管 `metric_info` 的结构与字段，
`formula` 正是这份基线已登记的 12 列之一，见
`metric-governance#metric_info 结构`），用 `## ADDED Requirements`
（确实是此前不存在的四条新需求，只是加在既有基线里）。

**这也是四问的第一次实战：它给出的答案是「不该新开」。**
（`result-invariants` 是没走这四问的产物，评估结论是「拆不干净、保留」；
本变更是反方向 —— 本来默认新开，被第 1 问拦下来改落点。）

## 与既有约束的关系

- **不违反「唯一来源」**（`metric-governance#唯一来源 [L0]`）：口径仍只来自
  `metric_info` 表，本变更没有在 prompt 或代码里新增任何公式字面量。
  `format_metric_infos` 只是渲染器，不含口径知识。
  （测过的反例：`metric-governance` 禁止「在提示词里写口径」——本变更加的是
  「把表里的口径渲染出来」的要求，不是口径本身。）
- **不违反「指标口径（formula）」**（`metric-governance#指标口径（formula）`）：
  formula 用全限定列名，本变更原样透传，不做任何改写。
- **不改 `validate_sql`**：七项检查一项不动。本变更不声称能拦住 C26/C27
  这类错误，只改善模型的输入。

## 结论

**判定：部分成立。「A + B 组合」有效（10/10），且对照实验证明 A、B 各自单独有效
（9/10 与 10/10）；但两者都不充分，E4 的必要性未下降。**

上一轮写过「假设成立」，并在限定里承认「归因不纯、需补对照」。对照已补（见二、三节），
结论据此修正：**不是「主因是提示词点名」，也不是「口径行就够了」——
是「两个都有效、都不够」。**

### 一、实测数据（第 1 组：A + B）

C26 / C27 各跑 5 次（单轮 `--only C26,C27`，独立进程），逐次记录分母形态：

| 用例 | 轮次 | 分母形态 | 通过 |
|---|---|---|---|
| C26 | r0 | `COUNT(DISTINCT d.date_id)` | ✓ |
| C26 | r1 | `COUNT(DISTINCT s.date_id)` | ✓ |
| C26 | r2 | `COUNT(DISTINCT sd.date_id)` | ✓ |
| C26 | r3 | `COUNT(DISTINCT s.date_id)` | ✓ |
| C26 | r4 | `COUNT(DISTINCT date_id)` | ✓ |
| C27 | r0 | `COUNT(DISTINCT d.store_id)` / `COUNT(DISTINCT d.date_id)` | ✓ |
| C27 | r1 | `COUNT(DISTINCT d.store_id)` / `COUNT(DISTINCT d.date_id)` | ✓ |
| C27 | r2 | `COUNT(DISTINCT s.store_id)` / `COUNT(DISTINCT s.date_id)` | ✓ |
| C27 | r3 | `COUNT(DISTINCT s.store_id)` / `COUNT(DISTINCT s.date_id)` | ✓ |
| C27 | r4 | `COUNT(DISTINCT dws_store_day.store_id)` / `COUNT(DISTINCT dws_store_day.date_id)` | ✓ |

**整数字面量：0 次。其他形态：0 次。** 全量 `--runs 3` 的另外 6 次（3+3）同样是 COUNT。
第 1 组合计 16 次执行，16 次用 `COUNT(DISTINCT ...)`。

**C26 的形态变化是本变更最直接的证据**：

| | 改造前 | 改造后 |
|---|---|---|
| C26 分母 | `/ 22`（照抄 description 的「共 22 天」） | `/ COUNT(DISTINCT d.date_id)` |
| C26 表 | `ads_store_month`（月粒度） | `dws_store_day`（日粒度，与 formula 一致） |
| 依赖 | 数据恰好 22 天 | 不依赖 |

它不只换掉了常数，**连表都换回了 formula 指定的粒度**——这是「读到公式」而非「又抄到一个数字」的迹象。

### 二、对照实验：A 与 B 各自的有效性（2026-12-28 补做）

上一轮只有「A + B」的 10/10，无法分离归因。补做三组对照（每组 C26 / C27 各 5 次）：

| 组 | 变量 | C26 分母形态（5 次） | C27 分母形态（5 次） | 用 COUNT |
|---|---|---|---|---|
| 1 | A + B | 全 `COUNT(DISTINCT date_id)` | 全双 `COUNT(DISTINCT ...)` | 10/10 |
| 2 | **只有 A**（删第 6 条） | `COUNT(DISTINCT)` ×4；**`/ 22`** ×1 | 全双 `COUNT(DISTINCT ...)` | **9/10** |
| 3 | **只有 B**（删口径行） | 全 `COUNT(DISTINCT)` ×5 | 全双 `COUNT(DISTINCT ...)` | **10/10** |

**按预定判据：两组都 ≥8/10** → 落入「两者各自都有效」一档，不是「B 是主因」。

但这条判据在第 3 组上有盲区，必须写明：**第 3 组并非「纯提示词」对照组**——
`description` 本来就写着 formula 的散文原文（22/24 逐字一致，这是改造前就存在的）。
模型不是「没有结构化口径」，而是「从散文里读到了口径，只是没有『口径：』这个标签」。
**第 3 组实际测的是「散文 + 提示词」，不是「零信息 + 提示词」。**

### 三、A 单独不足：第 2 组 R4 的 `/ 22`

第 2 组第 5 次（R4）的 C26 生成了：

```sql
SELECT SUM(gmv) / 22 / (SELECT SUM(area_sqm) FROM dim_store) AS sales_per_sqm
FROM ads_store_month WHERE month_key = '2026-11';
```

**`/22` 在没有第 6 条的情况下又回来了，且因数据恰好 22 天而 PASS。**

这条同时证明两件事：

1. **A 不能保证模型用 COUNT**——它只提供信息，不构成约束。
2. **「通过」不等于「做对」**。若只看 passed（10/10），会把这个 `/22` 算成成功。
   本表的分母形态是逐条读 SQL 判定的，不是按 PASS 计数。

这条也正是 `roadmap/11` 里「C26 的正确依赖照抄描述里的具体天数」那条脆弱性条目的
**第二次现场确认**（第一次是改造前的 5 次全 `/22`）。

### 四、归属：两个变量不正交

A 给出「该用 `COUNT(DISTINCT date_id)`」，B 强化「必须用 `COUNT(DISTINCT ...)`，不得换常数」。
**B 的作用对象恰好就是 A 渲染出的那一行。** 因此任何「只留一个」的对照都残留另一个的间接影响：

- 第 2 组：删了 B，但 description 仍在提供口径散文
- 第 3 组：删了口径行，但 description 仍在提供口径散文

**结论：本实验能证明「A 与 B 各自单独有效」，不能证明「谁是主因」。**
要真正分离，需要再造一组「description 里的 formula 散文也一并去掉」——
而那是另一个变更（`metric-governance` 的仓配范围），本次不做。

### 五、对 E4 的建议（据对照结果修正）

| 项 | 上一轮判断 | **对照后修正** |
|---|---|---|
| E4 是否「必须」 | 降为「可选」 | **仍为「必须」，不得降级** |
| 理由 | 「口径行看起来有效」 | ① A 单独只有 9/10，且 R4 出现 `/22`；② B 只覆盖被点名的形态（`COUNT(DISTINCT`+date），对占比分母、达成率分子零覆盖；③ 两者都不构成约束，只提高概率 |

**一句话**：A 与 B 各自单独有效（9/10 与 10/10），但都不充分——
A 无约束力（`/22` 复现），B 无泛化性（只对点名的形态有效）。
**E4（模板编译，把口径变成确定性 SQL）的必要性没有下降，反而因为
「`/22` 在无 B 时复现」得到了更强证据。**

### 六、仍然存在的局限

- **样本窄**：2 条用例、24 个指标里的 2 个；两条 formula 都触发天数警告。
  **未验证**：只有「口径：」一行、无警告的指标（`AOV`、`discount_rate`）。
- **基线不低**：C26 改造前历史 35/4（89%）、C27 33/2（94%）。
- **通过率无法区分对错**：第 2 组 R4 的 `/22` PASS 是直接反例。


