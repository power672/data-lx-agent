# Verification: baseline-sync

> 验收证据汇总。**结论先行**：两份基线的 6 处 delta 全部落地，
> `openspec validate --specs` 9 passed、`baseline-sync` valid，
> 单测 164、探针七条 PASS、三性质 PASS。
> 验收项 3 有两处机制性残留（openspec 不允许通过 delta 修改），已接受并记账。
>
> 验证时间：2026-12-17　验证人：本变更执行者　数据版本：20261109–20261208

## 一、两份基线的过期清单

`eval-contract`：

| # | 位置 | 原文 | 实际 |
|---|---|---|---|
| 1 | Purpose 段 | 「13 条护栏用例、5 类判定器」 | 37 条、9 类 |
| 2 | 用例集 requirement | 「13 条具名用例」+ 完整 C01–C13 表 | 37 条，24 条不在表内 |
| 3 | 判定器 requirement | 「五类」 | 9 类（`single`/`top1`/`one_of`/`result_set` 为新增） |
| 4 | 门禁 requirement | 「通过数 ≥ 总数 − 1（允许 1 条抖动）」 | 该规则 2026-12-16 已删，契约与实现相反 |
| 5 | 门禁退出码表 | 「通过数 < 总数 − 1」 | 「任一非 known_fail 未通过」 |
| 6 | 用例集 requirement | 「`as_of` 统一 20261209」 | 4 种取值、2 种格式 |

`metric-governance`：

| # | 位置 | 原文 | 实际 |
|---|---|---|---|
| 1 | 24 个指标的范围 | 「20 启用 / 4 停用」 | 17 / 7（2026-12-16 停 `yoy`/`sssg`/`closure_rate`） |
| 2 | 同上的 Scenario | 「GIVEN 4 个指标依赖尚未造数」 | 7 个停用 |
| 3 | 验收标准清单 | 「启用 = 20，停用 = 4」 | 17 / 7 |
| 4 | 链式模型元数据范围 | 「20 个启用、4 个停用并带原因」 | 17 / 7 |
| 5 | 口径变更流程 | 「跑评测（27 条口径用例必须全过）」 | 无 27 条分组（实际 `chain` 32 + `scope` 5） |

**真值现场核对**（`meta` 库，2026-12-17）：

```
SELECT enabled, COUNT(*) FROM metric_info GROUP BY enabled  →  (1,17) (0,7)
SELECT name FROM metric_info WHERE enabled=0
  →  closure_rate, inventory_turnover_days, labor_efficiency,
     out_of_stock_rate, sell_through_rate, sssg, yoy
SELECT COUNT(*) FROM metric_info WHERE enabled=0 AND (disabled_reason IS NULL OR disabled_reason='')
  →  0
SELECT COUNT(*) FROM table_info  →  10
```

用例侧：37 条（`exact` 23 / `rows` 4 / `refused` 4 / `ranking` 3 / `empty` 3 / `result_set` 1），
`run_eval.py` 实分派 9 类，`ceil(N/2)` 多轮判定，无「总数 − 1」判据。

## 二、`rows` 判据按实现写准

原文写「以单个非数值列作字典键比对」，**不足以描述实现**。`run_eval.py:_judge`：

```python
keys = list(rows[0].keys())
dim_keys   = [k for k in keys if not _is_number(rows[0][k])]
metric_keys= [k for k in keys if     _is_number(rows[0][k])]
if len(dim_keys) != 1:            # 恰好一个非数值列
    return False, f'无法定位维度列: dims={dim_keys} metrics={metric_keys}'
if not metric_keys:
    return False, f'未找到数值列: keys={keys}'
for mk in metric_keys:            # 任一数值列能完整匹配即通过
    actual_map = {str(r[dim_key]): r[mk] for r in rows}
    ...
```

所以契约写为：**恰好一个非数值列作键（否则 FAIL），任一数值列能完整匹配期望映射即通过**
（模型多给指标不算错）。这决定了 C32（Top10 商品明细）能用 `rows`
（有唯一分组键 `product_name`），而 C31（单店订单明细）必须用 `result_set`。

## 三、验收结果

| # | 检查 | 结果 |
|---|---|---|
| 1 | `openspec validate --specs` | ✅ 9 passed, 0 failed |
| 2 | `openspec validate baseline-sync` | ✅ valid |
| 3 | grep 无过期字样 | ⚠️ 达成，除两处机制性残留（第四节） |
| 4 | pytest | ✅ 164 passed |
| 5 | 探针七条 | ✅ `[check_contracts] PASS` |
| 6 | 三条性质 | ✅ 36/36、78/78（跳 12）、性质三 PASS |

## 四、验收项 3 的验证方法

不能只在**当前基线**上 grep——delta 尚未应用，基线本来就是旧的。
做法：把 `openspec/` 复制到临时目录，真跑一次 `openspec archive baseline-sync`，
再 grep 应用后的基线。

应用后残留：

```
eval-contract/spec.md:7  评测基线契约：定义 13 条护栏用例、5 类判定器与门禁阈值，
eval-contract/spec.md:60 #### Scenario: 五类判定可分派
```

`总数 − 1` / `允许 1 条抖动` / `20 启用` / `4 个停用` / `27 条` **均 0 处**。

## 五、两处机制性残留（无法通过 delta 修改）

| # | 位置 | 内容 | 为什么改不了 |
|---|---|---|---|
| 1 | `eval-contract/spec.md` Purpose 段 | 仍写「13 条护栏用例、5 类判定器」 | Purpose 不是 requirement，`MODIFIED` 报「not found」；`ADDED` 只能追加不能替换 |
| 2 | `eval-contract/spec.md` 场景名「五类判定可分派」 | 名字里的「五类」已过时 | openspec 按场景名比对，改名会让 `MODIFIED` 报「omits scenario」；只能 `REMOVED` + `ADDED` 重建整个 requirement，会牵动 requirement 名 |

**两处的正文内容都已是正确的**（表格列 9 类、门禁写「非 known_fail 全过」），
残留只在这两处的**标签/前言**里。

**实测证据**（三次实验，均在临时副本上做）：

| 尝试 | 报错 |
|---|---|
| 把 Purpose 当 requirement 改 | `Archive would refuse this delta: eval-contract MODIFIED failed for header "### Requirement: Purpose" - not found` |
| 场景改名 `五类→九类` | `MODIFIED "判定器" omits scenario(s) the current spec still has: "五类判定可分派"` |
| 删掉该场景 | 同上 |
| 保留原名、改内容 + 新增场景 | ✅ 通过 |

`REMOVED` + `ADDED` 重建路线实测也能通过校验，但代价是 requirement 名从
「判定器」变成「判定器（九类）」，历史追溯会断。

**处置**：不采用 REMOVED+ADDED（代价是改 requirement 名，影响追溯）。
记为已知限制，见 `roadmap/11` 待升级项。

## 六、顺带修掉一个真 bug（`check_properties.py`）

跑验收项 6 时，在**干净环境**（`PYTHONIOENCODING` / `PYTHONUTF8` 均为空）下失败：

```
check_properties.py:584  skipped.append(f"{cid}（自带过滤⊆辖域）")
→ UnicodeEncodeError: 'gbk' codec can't encode character '\u2286' in position 38
→ traceback 退出（exit 1）
```

**这不是「显示乱码」，是脚本崩了、性质三一次都没执行。**
性质一 36/36、性质二 36/36 都跑完了，崩在性质二收尾的打印上：

```
File "check_properties.py", line 639, in _property_scope_closed
    print(f"  小计 {passed}/{effective} 通过（跳过 {len(skipped)}：{', '.join(skipped)}）")
UnicodeEncodeError: 'gbk' codec can't encode character '\u2286'
```

修法：文件头显式重配 stdout。

```python
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
```

**为什么 reconfigure 而不是换字符**：换掉 `⊆` 只是躲开这一个字符，
下一个非 GBK 字符还会崩；而且 `⊆`（U+2286）本身有意义——「自带选择器是辖域子集」
这句话换成一个字都说不清。

修复后同一干净环境：`性质一 36/36`、`性质二 78/78（跳过 12）`、
`性质三 PASS`、`[check_properties] PASS`、EXIT=0。

**这条债的性质值得记**：它与判据 15（subprocess 必须显式 `encoding="utf-8"`）
是同一类，但更隐蔽——**不是子进程编码，是脚本自己 print 到控制台的编码**。
判据 15 管不到它，因为它不涉及 `subprocess.run`。

## 七、`as_of` 格式不统一（记账）

实测分布：

| 取值 | 条数 |
|---|---|
| `2026-12-09` | 27 |
| `20261209` | 6 |
| `2026-12-08` | 3 |
| `20261206` | 1 |

共 4 种取值、2 种格式。契约原写「统一 20261209」，既错值也错格式。
本次只如实记为「逐条显式声明，不要求跨用例格式统一」，
**不在本变更内改 `cases_chain.yaml`**——格式统一属另一变更。
测试全过说明解析层两种格式都吃。
