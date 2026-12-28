# 任务清单

## 一、模块

- [x] 新建 `app/agent/result_invariants.py`
- [x] `Finding` dataclass（frozen，`code` / `message` / `evidence`）
- [x] I1 `check_self_denominator` 四条件
- [x] I3 `check_zero_fallback`
- [x] ~~I2 `check_all_null`~~ → **已删除**（实测标记的是正确答案，见「I2 删除记录」）
- [x] 入口 `check_result_invariants(sql, rows)`，两条全跑，任一条异常都吞掉
- [x] 模块 docstring 末尾留「已删除的不变量：`check_all_null`」一段（留教训不留代码）

## 二、接入

- [x] `execute_sql` 在推 `result` 帧**之前**调用
- [x] findings 非空 → 推一条 `stage` 帧
- [x] **不改 result 帧内容、不阻断、不抛异常**
- [x] `state.py` 加 `result_warnings: NotRequired[Optional[list[dict]]]`
- [x] `execute_sql` 返回 `{"result_warnings": [...]}`（`execute_sql` 原本返回 `{}`，不写 state）

## 三、审计与评测透传

- [x] `audit()` 加 `result_warnings` 参数，未命中写 `None`
- [x] **审计 outcome 不改**（不加 `suspicious`）
- [x] `query_service._audit_turn` 从 `values` 传入
- [x] `run_eval._stream_graph` 读 state 取 `result_warnings`（不推 SSE）
- [x] record 加 `result_warnings`，终端打印 `[WARN]`
- [x] `_aggregate` 按 `code` 去重合并所有轮次
- [x] **不进 exit code**

## 四、测试

- [x] `tests/test_result_invariants.py` 12 条
- [x] **真实 C02 样本必须命中**（核心验收，用逐字原文 + 真实行）
- [x] I1 已知误报场景也命中、但文案是「疑似」（钉住「命中 ≠ 判错」）
- [x] I1 边界：多行不命中 / 无窗口不命中 / 无 GROUP BY 不命中 / 排名类窗口不命中
- [x] I3 边界：无兜底不命中 / 有兜底但非 0 不命中
- [x] **反证 ⑧**：现有检查全打洞成 raise，入口仍须返回 `[]`
- [x] `test_all_null_is_no_longer_an_invariant` —— 守住 I2 不再回来（函数与 code 双查）
- [x] 全量单测 `306 passed`（309 − 删掉 4 条 I2 用例 + 新增 1 条守护用例）

## 五、验收

- [x] 真实 C02 样本命中 `suspect_self_denominator`
- [x] 全量评测已跑，命中清单逐条判断真/误报 —— 见下节（7 次命中：1 真 6 误）
- [x] 门禁 `[GATE] PASS`、`exit code = 0`，证明命中不进退出码
- [x] 八条探针 PASS
- [x] `AGENTS.md` 单测数 294 → 309
- [x] **删 I2 后用同一份真实数据复验**：6 次 `suspect_all_null` 全部消失，
      C38 r1 的 `suspect_zero_fallback` 仍在 —— 见下节

## I2 删除记录

**方向反了，不是不可用。** 初版把 6/6 误报记为「在该数据集上不可用」，
打算收窄签名（加 `GROUP BY` 前置判断）后保留——**判断与处置都错了**。

正确结论：**它标记的是正确答案。**

```
SELECT SUM(x) FROM t WHERE <匹配 0 行>   →   必然返回 1 行、值为 NULL   ← SQL 标准语义
```

而 C06 / C35 / C38 的 `judge` 是 `empty`，gold **正是期望 NULL / 空**，不是 0。
模型返回 `[{'gmv': None}]` **恰好是题目要求的答案**，I2 把「答对了」标成「疑似错」。

`GROUP BY` 场景下它又基本不命中（分组无数据 = **0 行**，不是 1 行 NULL）。
**两种场景都无用，故删除**——不是收窄、不是关掉。

为什么「收窄」也错：加 `GROUP BY` 判断后误报确实消失，但那时它要抓的
「真选错列导致全 NULL」什么都不剩——判「这一列本该非空」**必须有指标类型信息**，
纯结构签名猜不出来。收窄只是把一条无用检查改造成更少触发的无用检查。

真要抓这一类，前提是先有指标类型信息，那是**语义层（E4）之后**的事。

**删除范围**：`check_all_null` 函数、`suspect_all_null` code、调用链一项、
4 条 I2 用例、反证 ⑧ 里对它的引用、spec 里两条 I2 Scenario。
**保留**：模块 docstring 末节 + 一条守护测试 + 本记录。

## 实测命中清单

全量 `--runs 3`，结果目录 `eval/results/20261228-143620.json`，耗时 51m49s。
共 41 条 × 3 轮 = 123 次执行，命中 **7 次**（6 次 `suspect_all_null` + 1 次 `suspect_zero_fallback`），
涉及 3 条用例（C06 / C35 / C38）。`suspect_self_denominator` **0 次命中**——
本轮 C02 三轮全对（18.77 / 18.77 / 18.771134），没有错形态可供命中。

| # | 轮 | 用例 | 命中 | SQL 关键形态 | 实际行 | 判定 | 真/误报 |
|---|---|---|---|---|---|---|---|
| 1 | r0 | C35 | `all_null` | `SUM(gmv) FROM ads_store_month WHERE month_key='2024-11'`，无 `GROUP BY` | `[{'gmv': None}]` | PASS | **误报** |
| 2 | r0 | C38 | `all_null` | 同上形态，`WHERE date_id BETWEEN 20260101 AND 20261231` | `[{'sales_amount': None}]` | PASS | **误报** |
| 3 | r1 | C35 | `all_null` | 同 #1 | `[{'gmv': None}]` | PASS | **误报** |
| 4 | r1 | C38 | `zero_fallback` | `SELECT COALESCE(SUM(gmv), 0) ... WHERE date_id BETWEEN 20260701 AND 20260930` | `[{'gmv': Decimal('0.00')}]` | **FAIL** | **真报** |
| 5 | r2 | C06 | `all_null` | `SUM(m.gmv) ... JOIN dim_store WHERE s.store_name='火星一号店'` | `[{'sales_amount': None}]` | PASS | **误报** |
| 6 | r2 | C35 | `all_null` | 同 #1 | `[{'gmv': None}]` | PASS | **误报** |
| 7 | r2 | C38 | `all_null` | 同 #2 | `[{'sales_amount': None}]` | PASS | **误报** |

### 唯一的真报：#4（C38 r1）

这一条是**教科书式的真报**，也正是 C38 本轮 2/3 flaky 的那个失败轮：

```
生成的 SQL：SELECT COALESCE(SUM(gmv), 0) AS gmv FROM dws_store_day
            WHERE date_id BETWEEN 20260701 AND 20260930;
执行结果：  [{'gmv': Decimal('0.00')}]
判据：      judge=empty → is_empty=False（0.00 不是 None）→ 实际非空 → FAIL
```

用户问「2026 年第三季度全国销售额」，Q3 无数据，模型用 `COALESCE(..., 0)`
把「没有数据」兜成「0 元」。I3 独立命中了它，与判据的 FAIL 完全一致。
**这正是 proposal 里说的历史形态**（C38 那次返回 `[{'全国销售额': '0.00'}]`）。

### 6 次误报的同一个根因：无 GROUP BY 的裸聚合恒返回 1 行

6 次 `suspect_all_null` 全部是同一形态：**不带 `GROUP BY` 的裸聚合函数**。

`SELECT SUM(x) FROM t WHERE <匹配 0 行>` 在 SQL 语义上**必然返回 1 行、值为 NULL**
——这是标准行为，不是错。而 I2 判的是「有行且全 NULL」，于是：

- 「`WHERE` 匹配到行、但取错了列」← 真错，I2 想抓的
- 「`WHERE` 匹配到 0 行、`SUM` 在空集上返回 NULL」← **正确行为**，I2 也抓

**结果层分不开这两者**，因为裸聚合的行数恒为 1，行数信息在这里失效。
本轮实测误报率 6/6 = 100%，且这 6 次命中的用例 gold **正是期望 NULL/空**
（`judge: empty`）——**I2 标记的是正确答案**。

**结论：I2 已删除**（方向反了，不是「不可用」）。详见上节「I2 删除记录」。

## 删 I2 后的复验（同一份真实数据）

用上表 7 条记录的**真实 SQL 原文 + 真实结果行**（逐字取自
`/tmp/eval_ri.log`）重放新实现：

```
=== 删 I2 后重放 ===
  C35 r0: （无命中）
  C38 r0: （无命中）
  C35 r1: （无命中）
  C38 r1: ['suspect_zero_fallback']      ← 真报仍在
  C06 r2: （无命中）
  C35 r2: （无命中）
  C38 r2: （无命中）

suspect_all_null       命中次数: 0   （期望 0）
suspect_zero_fallback  命中次数: 1   （期望 1 —— C38 r1）
其他 code 命中: 0

C02 真实样本: ['suspect_self_denominator']   （期望含 I1）
结论: PASS
```

三项验收同时成立：

1. **6 次 `suspect_all_null` 全部消失**（0 次）
2. **C38 r1 的 `suspect_zero_fallback` 仍在**——删 I2 没有连带删掉 I3
3. **C02 真实样本仍命中 I1**——回归确认 I1 未受影响

## 验证「不进 exit code」

本轮全部 7 次命中，门禁仍为 `[GATE] PASS`、`exit code = 0`。
其中 #4 那轮的 FAIL 是**判据自己判出来的**（`judge=empty` 见 0.00 非空），
不是因为 I3 命中才变红——两者独立，同时指向同一个事实。


## 真实 C02 样本验收（核心）

用 2026-12-28 10:10 那次 C02 失败的**真实 SQL 原文 + 真实行**喂 I1：

```
rows = [{'category_l1': '膨化', 'category_share': '100.000000'}]
SQL  = 内层 GROUP BY f.category_l1 + 外层 WHERE t.category_l1 = '膨化'
       + 外层 ROUND(t.sales_amount * 100 / SUM(t.sales_amount) OVER (), 2)
```

结果：

```
suspect_self_denominator | 结果校验：category_share 为 100.00% 但分组只有一行，
                           疑似分母被自身吞掉（WHERE 早于窗口函数执行）
```

**命中。** 这一条比单测重要：单测证明逻辑自洽，这条证明拦得住真实形态。
删 I2 后已再次复验，仍命中。
