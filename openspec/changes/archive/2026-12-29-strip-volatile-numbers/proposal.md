# 删掉 prompt 里会漂的具体数字（strip-volatile-numbers）

## Why

`metric-formula-to-agent` 让结构化 `formula` 到达模型之后，`description` 里
仍留着**会随数据快照漂移的具体数字**。它们现在是两个独立的隐患：

1. **`sales_per_sqm` 的 description 把两个不同范围混成一句。**
   原文：「当前数据覆盖 2026-11-09~11-30 共 22 天；若按 30 天摊会把无数据的
   8 天当作"营业但零销售"，使结果偏低约 27%。」
   - **前提已失效**：实测 `dws_store_day` 覆盖 2026-11-09 ~ **2026-12-08**（30 天），
     不是 11-30。这句话把「11 月的覆盖（22 天）」写成了「当前数据覆盖」。
   - **它给模型一个现成的数字可抄**：C26 历史上的实际 SQL 就是
     `SUM(a.gmv) / 22 / (SELECT SUM(area_sqm) ...)`，逐字照抄了这个数。
   - **它会漂**：换月份、补数据立刻错。实测 12 月正确值 97.5823，
     抄 `/22` 得 35.4845（错 2.75 倍）。

2. **`customer_count` 的「量级约 100 倍」也已经不准。**
   实测来客数 / 月活：11 月 106.6、12 月 35.5、7 天窗 36.5、21 天窗 102.5。
   这句话只在 11 月成立。

3. **`prompts/generate_sql.prompt` 第 6 条自己带两个真数。**
   `metric-formula-to-agent` 落地时写的是「不得替换成常数（**如 30、22**）」——
   22 与 30 恰好是这份数据里真实存在的两个天数。虽是反例，但它让 `22`
   在 prompt 里有了**第二个出处**。删 description 并不能把它删掉。

**判据**：prompt 全文里不出现任何「能被抄去当分母/分子、且当前恰好为真」的整数。
「举例更清楚」这个理由不成立——反例的作用是禁止，不是提供素材。

## What Changes

### 一、`conf/meta_config_chain.yaml` · `sales_per_sqm`

**删** 第 196 字起的 71 字：

```
当前数据覆盖 2026-11-09~11-30 共 22 天；若按 30 天摊会把无数据的 8 天当作"营业但零销售"，使结果偏低约 27%。
```

**保留** 前 196 字，一字不动。其中这句是唯一能进 prompt 的语义护栏：

```
分母的天数必须用「表里实际有数据的天数」，不得用自然月天数（DAY(LAST_DAY(...))）。
```

改后 267 → 196 字，**description 里不再有任何可当分母的整数**（已 grep 确认）。

### 二、`conf/meta_config_chain.yaml` · `customer_count`

```diff
- （逐日逐店去重后求和，量级约 100 倍）
+ （逐日逐店去重后求和，量级差一到两个数量级）
```

「一到两个数量级」覆盖实测 35.5~106.6 的全部窗口，不依赖具体快照。

### 三、`prompts/generate_sql.prompt` 第 6 条

```diff
- 6. 指标有「口径」时，必须按该口径的分子分母结构计算；口径里的 COUNT(DISTINCT ...)
-    不得替换成常数（如 30、22），也不得用 DAY(LAST_DAY(...)) 之类推算，分母要由数据算出
+ 6. 指标有「口径」时，必须按该口径的分子分母结构计算：口径里出现
+    COUNT(DISTINCT ...) 的分母，必须原样由数据算出，不得替换成任何常数，
+    也不得用「当月天数」「DAY(LAST_DAY(...))」之类推算
```

**仍是明确的反例禁令，但不再给出任何可抄的数字。** 刻意不用「如 999」这类
假占位符：一个不存在的数会让模型记住一个错的形状，而「任何常数」是全称禁止，
比举例更强。

### 四、`openspec/roadmap/11` 的 C26 脆弱性条目

该条目**整句引用**了被删的原描述。保留判断（「它抄了 description 里的具体天数」），
把原句引用改成「原句已于 2026-12-28 删除（`strip-volatile-numbers`）」。

⚠️ **`openspec/changes/archive/` 下零改动。** 归档的
`2026-12-28-metric-formula-to-agent/proposal.md` 里有 5 处引用同一句原文，
但那是**历史证据**（它记录的是「C26 抄了这句」这个事实），不是悬空引用。
铁律：不手改 `archive/`。本次 grep 会证明 `archive/` 下 0 个文件被改。

### 五、`app/agent/nodes/generate_sql.py` 的 `_DATE_DENOMINATOR_WARNING`

**用户点名 3 处 + 1 处引用，这第 5 处是自查发现的**：渲染给模型的告警行里
写着「不得写成 **30** 或 DAY(LAST_DAY(...))」。30 正是 `ads_store_month` 那条
C27 历史上真写过的常数，且这行**每次生成 SQL 都渲染**（`sales_per_sqm` /
`store_daily_avg_gmv` 命中 `_needs_date_warning` 时）。

```diff
- "⚠️ 分母的「天数」必须用 COUNT(DISTINCT date_id)，"
- "不得写成 30 或 DAY(LAST_DAY(...))"
+ "⚠️ 分母的「天数」必须用 COUNT(DISTINCT date_id)，"
+ "不得写成日历天数的常数或 DAY(LAST_DAY(...))"
```

验证：`re.findall(r'\d+', _DATE_DENOMINATOR_WARNING)` → 空。

### 六、重建知识库

```bash
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml
```

## 与既有约束的关系

- **不违反「唯一来源」**：改的是 description 文本，不碰 formula。
  `formula` 仍是权威口径，本次没有增删任何公式字面量。
- **不违反「指标口径（formula）」**：formula 一字未改。
- **不改 gold_sql**：改判据等于改题目。C26 / C27 的 `gold_sql` 零改动。
- **不改 `validate_sql`**：七项检查一项不动。

## 验收（可证伪）

**判据：C26 / C27 各跑 5 次，逐次读 SQL 判分母形态，不按 passed 计数。**
（依 `metric-formula-to-agent` 第 2 组 R4 的教训：按 passed 统计会把 `/22` 算成成功。）

**实测结果：10/10 全部用 `COUNT(DISTINCT ...)`，零字面量。**
prompt 里已无可抄的天数，这条判据成立。

## 但发现了更根本的缺陷（本次未修，只登记）

改完之后跑全量 `--runs 3`，C26 变成 **1/3**（单跑 10/10、按全量顺序单跑 5/5）。
追查后确认：**这既不是「抄数字」也不是「发明数字」，是第三形态——直接不算天数。**

根因不在 prompt，在管线：

`filter_table` 把口径公式要用的表**剪掉了**。26 轮实测里，**24 轮的 SQL 都用了
「可用表清单之外」的表**——C26 每一轮 `filter_table` 输出都是
`['ads_store_month', 'dim_store']`，从未保留 `dws_store_day`；而
`sales_per_sqm` 的 formula 是
`SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)/(...)`。

`filter_table` 看不见指标口径：它的 prompt 只有
`用户问题` + `候选表信息`，**没有 `metric_infos`**（`git log -S metric_infos --
app/agent/nodes/filter_table.py` 为空，从未传过）。它按「坪效 = GMV / 面积」
的直觉选表，很合理地只留 `ads_store_month` + `dim_store`——而那两张表里
**`ads_store_month` 没有 `date_id`**（只有 `month_key`），于是「天数」这个
分母在可用表里无列可算。

于是 C26 能通过与否，取决于模型**违抗**表清单：

| 轮次 | SQL 是否越出可用表清单 | 结果 |
|---|---|---|
| 全量 r0 / r1 | 否（严格用 `ads_store_month`） | 丢天数因子 → 2369.24 ✗ |
| 全量 r2 | 是（硬写 `dws_store_day`） | 107.6926 ✓ |
| 单跑 10 轮 | 全部越界 | 10/10 ✓ |

**这解释了那个「1/3 与 15/15 矛盾」**：不是顺序、不是长上下文、不是随机性——
是「越界」这件事本身在每轮都可能发生，全量那两轮恰好没越界。C26 此前的
全绿是**运气**，不是能力。

这条比本次的 `strip-volatile-numbers` 重要得多，且**不属于本次范围**
（要改的是 `filter_table` 的输入契约，是先开基线还是改既有节点，得走四问）。
已单独登记到 `openspec/roadmap/11`。

## 与 `metric-formula-to-agent` 的关系

`metric-formula-to-agent` 让 `formula` 到达了 `generate_sql` 的 prompt，
但**没有让它到达 `filter_table`**。口径的表清单因此只在最后一步生效，
而上一步已经把表删了。本次改动删掉可抄数字，把一个**潜在**缺陷
（抄 22 恰好对）变成了**显性**缺陷（不算天数就错）——这是进步，不是退步：
错误从不稳定的「碰巧对」变成了稳定的「可观测的错」。
