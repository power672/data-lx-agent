# 验收结论：scope-property-tests

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-15 |
| 范围 | 权限性质测试（注入恒等 / 辖域封闭 / 敏感列） |
| 输入 | `eval/cases_chain.yaml` 的 17 条 gold_sql（C07 无 gold_sql） |
| 脚本 | `data-lx-agent/scripts/check_properties.py`（862 行） |
| 入口 | `uv run python scripts/tools.py properties [--self-test] [--only C04]` |

## 三条性质

| 性质 | 覆盖 | 结果 |
|---|---|---|
| 一 · 注入恒等 | 17/17 条 | 全 PASS（含 C01/C08 的 LIMIT 并列按集合比） |
| 二 · 辖域封闭 | 3 身份 × 17 = 51 项，执行 33 项 | 33/33 PASS，跳过 18 项 |
| 三 · 敏感列 | area_cs × C18 | PASS：执行前拒绝，文案含「无权查看的字段：cost」 |

性质二逐身份明细：

| 身份 | 辖域 | 门店数 | 通过 | 跳过 |
|---|---|---|---|---|
| `region_east` | `/HQ/R01/` | 39 | 14/14 | 3（C06 空、C09/C14 自带 R01 过滤） |
| `store_cs01` | `/HQ/R03/R03-P07/R03-P07-长沙/` | 5 | 10/10 | 7（C06 空、C01/C03/C12/C15/C16/C18 自带长沙过滤） |
| `area_cs` | `/HQ/R03/R03-P07/` | 7 | 9/9 | 8（C06 空、其余自带过滤 ⊆ 辖域） |

## 阳性对照

| # | 做法 | 结果 |
|---|---|---|
| 1 | 注入改 S99999 | 16/17 FAIL（C06 因本就不存在、两侧皆 NULL 而 PASS，属正确行为） |
| 2 | 辖域扩到全 100 | 6/6 FAIL（聚合结果与全量相同） |
| 3 | 性质三改用 hq 身份 | FAIL「未拒绝——该身份竟然取到了 cost」 |

三个对照都能证伪：改对了输入，断言就从 PASS 翻成 FAIL。这一条比「跑通了」更重要——
若对照仍 PASS，说明断言无论输入如何都通过，等于没测。

## 实现中发现并修复的两个 bug

**bug 1 · 空真断言（性质二曾形同虚设）**

`_narrowing_is_subset_of_scope` 第一版写成「逐项检查，全过则 True」：

```python
for pattern in _own_path_likes(sql):
    if not any(pattern.startswith(p) for p in scope_paths):
        return False
return True          # ← 没有约束时也返回 True
```

一条自带过滤都没有的用例（如 C04 全国销售额），`_own_path_likes` 返回空列表，
循环不执行，直接 `return True`。后果：`region_east` 下 17 条跳了 11 条，
包括最该被检查的 C04。

第一轮输出「性质二 13/13 PASS」看着很好，实际 13 项里只有 6 项做了有效判定。
这正是「判据能跑，但测的不是想测的东西」。

修法：先判「一个约束都没有 → return False」（即未被辖域覆盖）。
修后覆盖从 13 项升到 33 项。

**bug 2 · 按列名比较导致假 FAIL**

`_normalize` 第一版用 `row.items()` 组字典比较。但注入经 `sqlglot.parse_one`
再 `ast.sql()` 回写，会给无别名的聚合表达式补空格：

```
注入前：ROUND(SUM(f.order_amount),2)
注入后：ROUND(SUM(f.order_amount), 2)
```

MySQL 拿表达式原文当结果列名，于是**每个键都变了，值一位没变**。
第一次跑性质一，17 条里 13 条判 DIFF。

修法：改用 `row.values()` 按列位置比。修后 17/17 PASS。
自检同步加了一条专测「仅列名不同、位置值相同 → 必须判相等」，守它不复发。

两者都属「判据能跑，但测的不是想测的东西」——与 `roadmap/13` 第 15 条同类问题。

## 自检（`--self-test`）六项

```
[check_properties] 加载 17 条用例（无 gold_sql：C07）
[self-test] 比较器能识别差异 …… OK
[self-test] 注入确实改写 SQL …… OK
[self-test] C04 注入不存在的门店后结果不同 …… OK
[self-test] 闸门能识别坏 SQL …… OK
[self-test] 性质一断言能证伪 …… OK
[self-test] 性质三断言能证伪 …… OK
[self-test] PASS
```

前四项是第一批发（骨架期）就有的；后两项本批新增，专门证明两条性质都能被证伪。

## 已知限制

1. **性质二跳过 18/33（35%）**：用例自带的选择器（如 `o.path LIKE '/HQ/R01/%'`）
   与身份辖域高度重合，故大量跳过。要提升覆盖率需新增「无自带过滤」的用例，
   属后续工作，不在本变更范围。

2. **C06 按「全 None」判定为空并跳过**：它实际返回 1 行 NULL，不是 0 行。
   若不跳过，`NULL == NULL` 在聚合比较里会得到「相等」，从而在性质二(b) 下误判。
   依据记于此，避免后来者以为漏了一条。

3. **`area_cs` 实际 7 店不是 5 店**：`principals.yaml` 注释写「覆盖该市 5 家门店」
   指的是 `store_cs01`；`area_cs` 的 `/HQ/R03/R03-P07/` 覆盖长沙 5 家 + 株洲 2 家。
   脚本按实查的 7 家跑，未硬编码。

4. **未覆盖生成侧**：模型产出的 SQL 是否扇出（`ads_store_month` JOIN `dim_date`
   放大 18.53 倍那类）不在本变更范围，由 `SEMANTIC-GAP-TAIL.md` 批次 B 负责。

5. **不覆盖运行时权限链路**：本脚本直连 dw、用假 runtime 直调节点函数，
   证明的是节点函数本身的性质，不含鉴权、SSE、会话归属等链路。那些由单测与评测覆盖。

## 结论

通过。三条性质全部落地，且每个都有阳性对照证明其能证伪。

实现过程中修掉的两个 bug 说明：这份测试本身也需要被测试——若无阳性对照，
bug 1 会让性质二在「13/13 PASS」的假象下什么也没测到。

## 归档后必做（不在 tasks 中，因其在归档后才可能成立）

1. **归档后重跑 `check_contracts.py` 七条，确认无回归**
   —— 注意：删除 5.3/5.4 后，七条在归档前就已全绿。
   归档本身可能影响的是 ⑥（archive 目录数），故仍需重跑确认。
2. **跑 `check_contracts.py --self-test`** —— 覆盖率 4/3/0
3. 两项都通过后，才算真收尾

> 这两项无法写入 tasks.md：归档动作执行时 tasks.md 被冻结，
> 归档后进 archive/ 不可手改。写在这里由 Owner 归档后执行。

**为什么这是死锁而非疏漏**：tasks.md 原有一项「5.3 探针七条 PASS」，
而探针④ 的判据是「在途变更的 tasks 全部勾选」。
于是 5.3 通过 ⟺ ④ 通过 ⟺ tasks 全勾 ⟺ 5.3 已勾，互为前提，
在归档前无论怎么努力都勾不上。
唯一出路是把 5.3 从 tasks 移除，改记在这里。
