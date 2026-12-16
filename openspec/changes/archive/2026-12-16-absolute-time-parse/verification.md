# 验收结论：absolute-time-parse

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-16 |
| 范围 | `add_extra_context._time_section` 改为始终输出「日期字段写法」模板 |
| 输入 | `eval/cases_chain.yaml` 29 条（C07 无 gold_sql） |
| 结论 | 通过。C26 由 3/5 升至 5/5，全量 28/28，`[GATE] PASS` |

## 一、根因：绝对时间不命中的连锁

`resolve_time.TIME_WORDS` 只有 11 个相对词（本周/上周/本月/上月/今年/…），
「2026 年 11 月」一个都不命中。日志里能直接看到：

```
app.agent.nodes.resolve_time:resolve_time:135 - 未识别时间范围：query=2026 年 11 月的坪效是多少
```

于是 `add_extra_context._time_section` 整段不出现（改前是「只在命中时输出」），
模型拿不到任何日期写法示例，只能自己编。编出来的典型形态：

```sql
WHERE date_id >= '2026-11-01' AND date_id < '2026-12-01'
-- MySQL: CAST('2026-11-01' AS UNSIGNED) = 2026
-- date_id >= 2026 AND date_id < 2026 → 恒假 → 0 行 → 取不出标量
```

元数据里补过 `date_id` 的类型说明，但补的是**否定式约束**
（「不得写成日期字符串」）。**「不准做什么」不能告诉模型「该做什么」。**

## 二、改动

| 文件 | 改动 |
|---|---|
| `app/agent/nodes/add_extra_context.py` | 新增 `_time_template()`；`_time_section` 改为「模板恒在 + 命中才追加范围」；`build_scope_hint` 组织段可选、日期段恒在 |

改前的 `_time_section` 输出（`time_range` 存在时）：

```
时间范围：week，20261130 ~ 20261206
统计请用 dim_date 的对应键（week_key='2026-W49'），不要用 date_id 区间近似。
```

改后，`time_range=None`（即「2026 年 11 月」这一类）也输出：

```
【日期字段写法】
- date_id：INT，格式 yyyyMMdd。例：2026 年 11 月 → date_id BETWEEN 20261101 AND 20261130
- month_key：字符串 'YYYY-MM'。例：'2026-11'
- week_key：字符串 'YYYY-Www'。例：'2026-W49'
注意 date_id 是整数，不要写成 '2026-11-01'。
```

改后，命中「上周」时（模板在前，范围在后）：

```
【日期字段写法】
- date_id：INT，格式 yyyyMMdd。例：2026 年 11 月 → date_id BETWEEN 20261101 AND 20261130
- month_key：字符串 'YYYY-MM'。例：'2026-11'
- week_key：字符串 'YYYY-Www'。例：'2026-W49'
注意 date_id 是整数，不要写成 '2026-11-01'。

时间范围：week，20261130 ~ 20261206
统计请用 dim_date 的对应键（week_key='2026-W49'），不要用 date_id 区间近似。
```

模板 5 行、带范围 8 行，未超 `≤8 行` 的约束。示例值取自当前数据真实存在的
（`dim_date` 实查：`date_id` 20261109~20261208、`month_key` 2026-11/2026-12、
`week_key` 2026-W46~W49）。

**分层不重叠**：模板只给「怎么写」，范围只给「写什么」。
尤其**不猜范围**——as_of 是 12-09 时问「2026 年 11 月」，
从 as_of 推会推成 12 月，比不推更糟。

## 三、验收

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | 模板出现在 prompt 里 | 三种 key 各有示例 | ✅ 5 行，见第二节 |
| 2 | C26 五轮 | 5/5，无 flaky | ✅ 5/5，`flaky=false` |
| 3 | 「上周」（C10） | 仍给具体范围且模板也在 | ✅ 3/3，8 行输出 |
| 4 | 全量 `--runs 3` | 不退化 | ✅ 28/28，`[GATE] PASS` |
| 5 | pytest / 探针 / 自检 | 不退化 | ✅ 150 passed / 7 条 PASS / SELF-TEST PASS |

### 2.2 C26 五轮逐轮

| 轮 | 结果 | 实际值 |
|---|---|---|
| r1 | PASS | 107.6926426928 |
| r2 | PASS | 107.6926426928 |
| r3 | PASS | 107.6926426928 |
| r4 | PASS | 107.6926426928 |
| r5 | PASS | 107.69 |

`marks = [True, True, True, True, True]`，`n_pass = 5`，`flaky = False`。

**最关键的一条证据**：这一轮日志里 `resolve_time` 依然报
「未识别时间范围」，但模型写对了：

```sql
SELECT ROUND(SUM(d.gmv) / COUNT(DISTINCT d.date_id) / (SELECT SUM(area_sqm) FROM dim_store), 2) AS sales_per_sqm
FROM dws_store_day d
WHERE d.date_id BETWEEN 20261101 AND 20261130;
```

即：**词表没改（本变更明确不做），命中依然为 0，靠模板就把写法纠正了。**
这正好分离出模板的独立贡献，也说明 A 步（扩词表）与本步不重叠。

对照改前（`20261216-163632.json`，同一问句五轮）：

| 版本 | marks | 通过率 | 失败轮原因 |
|---|---|---|---|
| 改前 | `[T, F, T, T, F]` | 3/5 | r2/r5「实际结果取不出任何标量」 |
| 改后 | `[T, T, T, T, T]` | **5/5** | — |

改前那两轮的失败原因就是 0 行——`date_id` 与日期字符串比较恒假。

### 2.3 C10（「上周全国销售额多少」）

```
[PASS] C10 上周全国销售额多少 (3/3)
期望 8892292.67 实际 8892292.67（容差 0.01）
```

相对时间路径未被破坏：`week_key='2026-W49'` 仍正确给出，
且模板与范围两段同时出现在 `scope_hint` 里。

### 2.4 全量 `--runs 3`

```
总准确率（不含 known_fail） 28/28 = 100.0%
  chain        23/23 (100%)
  scope        5/5 (100%)

flaky 1 条：C19(2/3)

known_fail 1/1（只记录，不计入通过率）
  [PASS] C13 今年销售额多少 (3/3) 期望 42574003.24 实际 42574003.24

[GATE] PASS 28/28
```

- C26 3/3、C10 3/3 均在这次全量里复现
- **C19 仍 flaky（2/3）**：这是既有问题（「本周 vs 上周」环比），
  与本变更无关——改前也是 2/3。不掩盖。
- C13 是 `known_fail`（`dim_date` 的 `month_key` 非唯一导致的扇出历史问题），
  本轮 3/3 通过，但仍按 `known_fail` 记录、不计入分母。

## 四、未做

| 项 | 原因 |
|---|---|
| 改 `resolve_time.TIME_WORDS` | 本变更明确不做，属后续 A 步 |
| 改 SQL 生成逻辑 | 同上 |
| 改 29 条用例 | 禁止 |
| 补时间范围推断 | 刻意不做：从 `as_of` 推绝对时间范围会推错（见第二节） |

## 五、下一变更的接口

A 步（扩绝对时间词表）落地后，`time_range` 会开始命中「2026 年 11 月」，
届时 `_time_section` 会自动追加「时间范围：month，20261101 ~ 20261130」
与 `month_key='2026-11'`。

**两段叠加后的输出仍需 ≤8 行**——这是 A 步要盯的约束。
本步已把模板压到 5 行，为范围段留了 3 行余量。
