---
# 语义层缺口 · 工作清单

> **本文件是批次 B/C/D 的路线图，随仓库提交。**
> 全部打勾（批次 E1）后删除，删除时一并提交。
> 关联：`scope-property-tests`（已完成）、`gate-contract`（待开）、`grain-metadata`（待开）
> 与 `roadmap/15-AI协作失效模式.md` 的分工：
> **15 记经验（长留）、本文件记待办（做完即删）。**
> 不要把复盘总结写进这里，也不要往 15 里塞待办。

## 一、这批问题是什么

现有守卫覆盖**形式**，不覆盖**含义**：

| 层 | 守什么 | C13 扇出 |
|---|---|---|
| AST 守卫 | 只读 / 单语句 / 无笛卡尔积 | ✅ 通过 |
| EXPLAIN | 语法 / 对象 / 权限 | ✅ 通过 |
| 辖域注入 | 行级范围 | ✅ 通过 |
| **语义** | **JOIN 粒度对不对、有没有扇出** | ❌ **无人管** |

`JOIN dim_date ON month_key` 是合法 SQL，算出的答案大 18.5 倍。

## 二、四个问题

### P1 · 扇出（JOIN 粒度错配）

**现象**：C13「今年销售额」生成 `JOIN dim_date ON month_key WHERE d.year_key=2026`，
得 788,908,743.58；正确值 42,574,003.24。已用手工 SQL 精确复现。

**根因**：
- `ads_store_month` 粒度 = 门店 × 月，当前 200 行（100 店 × 2 月）
- `dim_date` 粒度 = **日**，当前仅 30 行，覆盖 2026-11-09 ~ 2026-12-08
（month_key 是它的属性，非唯一键：`COUNT(DISTINCT month_key)=2`，行数 30）
- 按月键 JOIN → 每条月行 × 该月天数（2026-11 为 22，2026-12 为 8）
→ 200 行变 3000 行 → SUM 放大 **18.53 倍**

**行业做法**：声明粒度与唯一键（Kimball / dbt `unique` 测试），
JOIN 前断言连接键在右表唯一。

**我们的方案**：粒度与唯一键进元数据 + 静态扇出检测（见 B 批次）。

**复现 SQL**：
```sql
SELECT ROUND(SUM(m.gmv), 2) FROM dw.ads_store_month m
JOIN dw.dim_date d ON m.month_key = d.month_key
WHERE d.year_key = 2026;
-- 788908743.58
```

### P2 · 门禁违反自己的契约

**现象**：`passed >= total - 1` 允许 1 条失败，17/18 判 PASS。
**C13 这个真 bug 因此拿到了绿灯。**

**根因**：契约要求「三轮 ≥2 通过」，实现是单轮容忍 1 条失败。
这不是"未实现"，是**实现与契约相反**。该条目 2026-12-11 记入 roadmap/11，至今 4 天未动。

**活证据（2026-12-15）**：
```
[FAIL] C13 期望 42574003.24 实际 788908743.58
[GATE] PASS 17/18
```
→ 真失败被判 PASS

**行业做法**：Google 测试实践明确反对用重试掩盖失败；
flaky 用例应**隔离 + 修复**，不是静默放过。

**我们的方案**：按契约实现三轮 ≥2；失败用例进 quarantine 台账（见 C 批次）。

### P3 · 未被解析的字段会撒谎

**现象**：C17 的 `gold_sql` 引用不存在的列 `fact_order.private_label_amount`，
存在一天多无人发现——因为 `refused` 类用例的 gold_sql **从不执行**。

**机制性成因**：`run_eval.py:381` 在 `judge == 'refused'` 时直接 return，
gold_sql 从未被执行。

**已修**：改为 `dim_product.is_private_label` 关联 `fact_order_line`，
结果 0.1923 与历史实测 0.192289 一致。**并加了 EXPLAIN 闸门**（17 条逐条校验）。

**判据**：`roadmap/13` 第 14 条——未被解析的字段不得当作事实。

### P4 · 模型的表知识里没有粒度

**现象**：模型不知道 `dim_date` 是日粒度，所以敢按月 JOIN。

**行业做法**：schema 层消除陷阱优于提示词层教育。

**我们的方案**：加 `dim_month` 维表（唯一 month_key），让月粒度关联有正确目标（见 D 批次）。

**前提**：`dim_month` 的 month_key 必须唯一**且覆盖 `ads_store_month` 的全部月份**；
否则 JOIN 会变成漏行（另一种错），而不是扇出。

## 三、执行清单

### 批次 A · 已完成

- [x] **A1** 修 C17 的 gold_sql（不存在列 → 正确关联）
验收：执行得 0.1923，与历史值 0.192289 一致
- [x] **A2** gold_sql EXPLAIN 闸门（17 条逐条）
验收：坏 SQL `SELECT nope FROM dw.fact_order` 必须被列出
- [x] **A3** 探针 subprocess 补 `encoding="utf-8"`（2 处）
验收：`tools.py contracts --help` exit 0
- [x] **A4** `check_contracts` 补 argparse
验收：`--help` exit 0，不再"无视 --help 跑全部探针"
- [x] **A5** `tools.py` 登记 `properties` 子命令
验收：`test_all_scripts_registered` PASS

### 批次 B · 粒度元数据 + 扇出检测

- [ ] **B1** `meta.column_info` 加两列：`is_unique`(tinyint)、`grain`(varchar)
验收：`SHOW COLUMNS FROM meta.column_info` 含这两列
- [ ] **B2** 标注 14 张链式表的主键与唯一键
验收：`SELECT COUNT(*) FROM meta.column_info WHERE is_unique=1` > 0
- [ ] **B3** 标注每张表的 grain 描述（如「门店×月」「日」「订单行」）
验收：14 张表全部有非空 grain
- [ ] **B4** 新建 `app/agent/fanout_guard.py`：
解析 SQL 的 JOIN，对每个连接键查右表 `is_unique`；
非唯一 → 返回警告（含表名、键名、grain 差异说明）
验收：对 C13 的 SQL 返回警告；对正确写法返回空
- [ ] **B5** 接入 `validate_sql`：扇出警告时**拒绝执行**并给出可读原因
验收：在图中问「今年销售额多少」，被拒绝；
错误文案含「dim_date」「粒度」「扇出」三者

### 批次 C · 门禁按契约实现

- [ ] **C1** `run_eval.py` 增加 `--runs N`（默认 1）
验收：`--runs 3` 跑三轮，每轮输出独立的 passed/total
- [ ] **C2** 判定改为「N 轮中 ≥ ceil(N/2) 轮通过」
验收：构造一条"第 1 轮错、第 2/3 轮对"的用例 → 判 PASS 并标记 flaky
- [ ] **C3** 建立 `eval/quarantine.yaml`：记录已知 flaky 用例、原因、发现日期
验收：文件存在，schema 为 `- id / reason / since / owner`
- [ ] **C4** 移除 `passed >= total - 1` 容忍逻辑
验收：17/18 时 exit 1（当前是 0）
- [ ] **C5** C13 记入 quarantine（批次 B 落地前它会被反复判错）
验收：quarantine 含 C13，reason 写明「dim_date 月键 JOIN 扇出」
- [ ] **C6** quarantine 中的用例不计入准确率，但**必须打印**
验收：报告里单独一行「quarantine: C13（原因…）」

### 批次 D · Schema 层根治（优先级最低）

- [ ] **D1** 新增 `dw.dim_month`：month_key 唯一，含 year_key / month_no
验收：`SELECT COUNT(*) = COUNT(DISTINCT month_key)` 且
其 month_key 集合 ⊇ `ads_store_month` 的 month_key 集合
- [ ] **D2** 重建元数据知识库，把 dim_month 纳入召回
验收：问「今年销售额」时 `recall_column` 结果中出现 dim_month
- [ ] **D3** 连续 10 次评测观测
验收：不再出现「JOIN dim_date ON month_key」形态的 SQL
- [ ] **D4** 若 D3 达成，考虑从 `dim_date` 移除 month_key（彻底断掉陷阱）
⚠️ 破坏性改动，须评估所有既有 SQL

### 批次 E · 收尾

- [ ] **E1** 全部打勾后删除本文件
- [ ] **E2** 最终检查：pytest 102、探针七条 PASS、9 基线 passed、工作区干净

## 四、优先级与依赖

```
A（已完成）
↓
B（扇出检测）──┬──→ D（schema 根治，可延后）
↓           │
C（门禁契约）──┘
```

先做 B（能立刻拦住 C13 这类 SQL），再做 C（让门禁不再放行真失败）；
D 是根治手段但可延后——B 已经能挡住症状，D 只是让模型不再写出这种 SQL。

## 五、待定

| # | 事项 | 选项 |
|---|---|---|
| 1 | 扇出检测是「拒绝执行」还是「警告并执行」 | 拒绝更安全；但可能误杀合法的多对多聚合 |
| 2 | 门禁三轮是否每次都跑 | 日常 `--runs 1`（约 4.5 分钟），归档前 `--runs 3`（约 13 分钟） |
| 3 | quarantine 中的用例是否计入准确率 | 不计入，但报告必须单独打印一行 |
| 4 | quarantine 里的用例是否阻塞归档 | 不阻塞，但归档说明里必须列出 |
| 5 | `D4`（从 dim_date 移除 month_key）是否做 | 破坏性；建议只做 D1，保留 dim_date 不动 |

## 六、附录 · 具体定义

### 粒度标注示例

```
ads_store_month    grain=门店×月     unique=(store_id, month_key)
dim_date           grain=日          unique=date_id        （month_key 非唯一）
fact_order         grain=订单        unique=order_id
fact_order_line    grain=订单行      unique=(order_id, line_no)
dim_store          grain=门店        unique=store_id
dim_org            grain=组织节点    unique=org_id
dim_product        grain=SKU         unique=product_id
```

行数实查（2026-12-15）：`ads_store_month` 200、`dim_date` 30、`fact_order` 1180646、
`fact_order_line` 5427945、`dim_store` 100、`dim_org` 46、`dim_product` 1000。

### 扇出检测的判定逻辑

```
对 SQL 里每个 JOIN：
  右表 = join.right
  连接键 = ON 条件中属于右表的列
  查 meta.column_info: 右表.连接键 的 is_unique
  若 is_unique = 0 → 扇出警告，附两表 grain 说明
  若该列是复合唯一键的一部分但 ON 未含全部成员
    → 同样警告（部分匹配 = 不唯一）
```

### 已知的合法例外

```
fact_order_line JOIN dim_product ON product_id
→ product_id 在 dim_product 唯一，不触发

JOIN 非唯一列（如 ON category_l1）会触发 ——
这类聚合需先 GROUP BY 到粗粒度，或改写 SQL。
不支持"声明预期放大"（会增加语法复杂度）。
```

### 复现本次问题的最小实验

```sql
-- 正确：42574003.24
SELECT ROUND(SUM(order_amount),2) FROM dw.fact_order
WHERE date_id BETWEEN 20260101 AND 20261209;

-- 错误：788908743.58
SELECT ROUND(SUM(m.gmv),2) FROM dw.ads_store_month m
JOIN dw.dim_date d ON m.month_key = d.month_key
WHERE d.year_key = 2026;
```

差值：200 行 → 3000 行（15 倍行放大），金额放大 18.53 倍。
