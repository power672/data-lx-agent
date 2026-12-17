# Proposal: eval-coverage-2

## Why

上一轮 `eval-coverage` 把用例从 18 条扩到 29 条，但**明细 / 多轮 / 歧义
三类仍是 0 条**。这不是取舍，是没有能力写：那三类当时写不出可信的 gold。

写 G1/G2 的过程照出 6 个系统缺陷，其中 4 个现已修复：

| 缺陷 | 状态 |
|---|---|
| 不可加度量被跨粒度累加（达成率 4.33% vs 95.31%） | ✅ `non-additive-guard` |
| `date_id` 缺正向写法模板（模型写 `'2026-11-01'` 恒假） | ✅ `absolute-time-parse` |
| 小样本被构成漂移骗过（3/5→4/5 而零轮修复） | ✅ 方法学已记录 |
| `channel_share` 只按 `channel_type` 二分 | 未修（已登记） |
| `customer_visits` 指标未定义 | 未修（已登记） |
| 绝对时间不解析（词表 11 词） | 条件性：靠模板兜住，G5 失败才修 |

**修复之后，这些用例的 gold 才有意义。** 在此之前写 G3（明细）/ G6（歧义），
gold 会建在错误的地基上——用完再发现前两个缺陷，前面所有通过数都作废。

## What Changes

三批共 8 条用例，29 → 37（原计划 9 条 / 38 条，2.1 已移出，见第 4 节）：

- **甲批 G3 明细查询（3 条）**：单店单月明细、Top10 商品明细、明细 + 排序
- **乙批 G6 歧义与拒答（1 条）**：超出数据范围（原「语义歧义」已移出）
- **丙批 G5 时间词（3 条）+ G2 剩 1**：上周、显式区间、第三季度、
  `target_achievement`（95.31）

> **`result_set` 判据的实现也在本变更范围内**（`run_eval.py` +87 行、
> 新建 `tests/test_result_set_judge.py` 14 条）。
> 它原计划是独立变更 `eval-result-set`，实际并入本变更执行——
> 因为 C31 与它互为前提：没有判据 C31 过不了，没有 C31 判据无处验证。
> 追溯"谁加了 result_set 判据"时，查本变更的 verification 第二节。

## 不在本变更范围

- **G4 多轮追问 3 条**：`run_eval` 的 `thread_id` 是 `eval-{cid}-r{round_idx}`
  （每轮独立会话，为分辨 flaky 而设计），G4 需要同一 thread 连续两轮，
  必须给 case schema 加 `turns` 字段并改 `_stream_graph`。
  这属于评测框架增强，移到 `eval-multiturn`。
- **LIMIT 生效（原甲批第 3 条）**：`ensure_limit` 是确定性逻辑，
  已由 `tests/test_sql_guard.py` 覆盖。在评测集里重复测它是用昂贵工具测便宜的东西。

## 前置结论：判据怎么选（2026-12-16 调查）

明细类（G3）会产生几十到上千行，**判据选择决定 gold 怎么写**。
`run_eval.py` 现有 7 种判据，与明细相关的两个：

| judge | 行数要求 | 顺序 | 实现位置 |
|---|---|---|---|
| `rows` | **必须严格相等** | 不要求（按维度名做字典比对） | `run_eval.py:238` |
| `ranking` | **必须严格相等** | **要求**（逐位比名称+数值） | `run_eval.py:305` |

`exact` 只取第一个标量（`run_eval.py:296`，`gold_rows[0][0]`），
几十行的明细用 `exact` 等于只验第一行第一列 —— **不能用于明细**。

**LIMIT 的先后关系**：`validate_sql` 在 `ensure_limit` 后把补了 LIMIT 的
`new_sql` 写回 `state["sql"]`（`validate_sql.py:57-58, 86`），
`execute_sql` 直接执行 `state["sql"]`。所以**判据看到的是补 LIMIT 之后的结果集**，
而 gold_sql 不经 `validate_sql`、**不补 LIMIT**。两者行数会不一致 ——
这就是 G3 的 gold 与模型 SQL **都必须显式写 ORDER BY** 的原因：
否则截断在哪一行由存储引擎决定，行数比对必然随机失败。

## What Does Not Change

- 不改判据实现（`run_eval.py`）
- 不改 `ensure_limit` 的 1000 上限
- 不改现有 29 条的 gold_sql 与期望值

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 三批 8 条全部落地 | 29 → **37** |
| 2 | 现有 29 条数值不变 | 逐条比对无变化 |
| 3 | 全量 `--runs 3` | 37 条不退化 |
| 4 | 用 37 条重跑扇出观测 | 记录触发次数，重判 `dim_month` |
| 5 | pytest / 探针七条 / 自检 | 不退化 |
| 6 | 三条全部收口后 | 删除 `STAGE3-TAIL.md` |

**37 条的组成**：现有 29 条（C01–C28、C30，其中 C29 空缺保留给达成率）
+ 甲批 3 条（G3 明细）+ 乙批 1 条（G6 超出数据范围）+ 丙批 4 条（G5 三条 + 达成率）。

G4 多轮 3 条不计入 37 —— 已移出至 `eval-multiturn`。
2.1 语义歧义 1 条不计入 37 —— 已移出至 `roadmap/11`（需 clarify 判据 + 产品先实现）。

## Risks

| 风险 | 对冲 |
|---|---|
| 明细 gold 行数多，模型难完全一致 | 甲批优先选行数可控的（单店单月） |
| `rows` 要求维度列恰好 1 个 | 明细 SQL 只投影 1 个非数值列 + 数值列 |
| 明细按 `order_id` 出，维度列被挤成 0 个 | `_is_number` 会把纯数字字符串判成 metric（`run_eval.py:140`），维度列一律用 `store_name` / `product_name` |
| G6 歧义无唯一正确答案，gold 写不出 | 用 `one_of`（多种合理解释任一命中）或 `empty`（正当拒答），不硬造单一期望值 |

## 关键陷阱（写用例前必读）

**`ensure_limit` 只补 LIMIT，不加 ORDER BY**（`sql_guard.py:169-190`）。
无 ORDER BY 的明细查询补 `LIMIT 1000` 后，返回哪 1000 行**由存储引擎决定**，
不可复现。所以 G3 的 gold 与模型 SQL **都必须显式写 ORDER BY**，
否则除 1.3（专测排序语义）以外的用例都会随机失败。
