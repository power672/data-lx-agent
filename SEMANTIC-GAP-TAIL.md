---
# 语义层缺口 · 工作清单

> **本文件是批次 B/C/D 的路线图，随仓库提交。**
> 全部打勾（批次 E1）后删除，删除时一并提交。
> 关联：`scope-property-tests`（已完成）、`gate-contract`（待开）、`grain-metadata`（待开）
> 与 `roadmap/15-AI协作失效模式.md` 的分工：
> **15 记经验（长留）、本文件记待办（做完即删）。**
> 不要把复盘总结写进这里，也不要往 15 里塞待办。
> 与 `roadmap/11-进度总览.md` §「待升级项与触发条件」的分工：
> **那边记「什么时候必须做」，本文件记「按什么顺序做」。**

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

> **为什么不写进 `meta.column_info`**：`meta_knowledge_service.build()`
> 每次都会 `truncate_all()` 再从 dw 的 information_schema 重建
> `column_info` / `table_info` / `metric_info`。
> 人手标注的粒度与唯一键会在下一次重建时被清空。
> **配置文件是"声明"，数据库表是"缓存"——声明不能放缓存里。**

- [x] **B1** 新建 `data-lx-agent/conf/grain.yaml`，
14 张链式表各一条，含 `grain`（一行代表什么）与 `unique`（唯一键）
说明：粒度与唯一键是**人声明的语义**，不是从 information_schema 能推断的，
故放配置文件；不要写进 `meta.column_info`（见本节开头引用块）
- [x] **B2** 填写 14 张表的 `unique`（复合键用列表）
验收：`SELECT COUNT(*) FROM information_schema.columns` 的每张表都能对上
- [x] **B3** 填写 14 张表的 `grain` 描述
验收：每张表的 grain 能一句话说清"一行是什么"
- [x] **B4** 新建 `app/agent/fanout_guard.py`：
解析 SQL 的每个 JOIN，取右表与连接键，
查 `conf/grain.yaml` 中右表的 `unique` 列表；
连接键不在 `unique` 里（或只是复合键的一部分）→ 返回扇出警告
（含表名、键名、两表 grain 说明）
右表未在 `grain.yaml` 声明 → 同样警告（未知不等于安全）
验收：① 对 C13 的 SQL 返回警告
      ② 对正确写法返回空
      ③ 对一张未在 grain.yaml 声明的表做 JOIN → 返回警告
      （三条都要有，③ 缺了那个分支就会写了但从不执行）
- [x] **B5** 接入 `validate_sql`：扇出警告时**拒绝执行**并给出可读原因
验收：在图中问「今年销售额多少」，被拒绝；
错误文案含「dim_date」「粒度」「扇出」三者

> 由 `grain-metadata` 落地（2026-12-15）：
> 实际位置是 `conf/grain.yaml` + `app/agent/fanout_guard.py`，
> 测试 13 条，17 条 gold_sql 零误杀。

### 批次 C · 门禁按契约实现

> 批次 C 的实际形态与原始描述有出入：C3/C5/C6 均采用 `known_fail`
> 而非新建 `quarantine.yaml`。原因是 `known_fail` 已实现"不计准确率 +
> 报告单列 + 不进退出码"，再建一套就是同一件事两个机制。

> **C4 必须在 B 之后，或在 C5 之后。**
> 移除 `passed >= total - 1` 后，C13 的扇出错误（17/18）会让每次评测都 FAIL。
> 先做 B 能拦住它；或先做 C5 把它记入 quarantine。

- [x] **C1** `--runs N`（默认 1）—— 已落地；`max(1, runs)` 兜底，防止 `range(0)` 导致静默 exit 0
- [x] **C2** 三轮 ≥2 —— 已落地；`flaky = passed and n_pass < runs`
- [x] **C3** 隔离机制 —— **未新建 quarantine.yaml**，改用已有 `known_fail`
+ `known_fail_reason` / `since` / `review_by`，由测试强制填写
- [x] **C4** 移除容忍逻辑 —— 已由 `gate-contract` 落地为 `passed != total`
（不是"改成 0 容忍"，是"非 known_fail 用例必须全过"）
- [x] **C5** C13 隔离 —— 已由 `gate-contract` 落地为 `known_fail: true`
+ reason / since / review_by（2027-03-15），**未新建 quarantine 文件**
- [x] **C6** 隔离项不计准确率且必须打印 —— 已落地（复用 `known_fail` 的既有行为）

### 批次 D · Schema 根治（先观测，再决定）

> **这些是"有条件才做"的项，不是待办。**
> 参考头部做法：**用触发率决定要不要往上修**，不按"治标/治本"二分拍脑袋。
> 触发率由 D0 观测；未达阈值时 D1/D2 不做，D4 明确不做。

- [ ] **D0** 观测扇出检测的触发率（本批次的前置条件，先做这个）
~~跑 3 次 `--runs 3` 全量（约 45 分钟，累计 54 条 SQL）~~
**重开条件（2026-12-16 更新）：待 `eval-coverage-2` 完成（41 条）后，
用 41 条 × 3 轮重跑观测。**
原口径「18 条 / 54 条 SQL 下 ≤1 次不做、≥3 次做」作废：
18 条里只有 4 个指标被覆盖，扇出场景本就没被测到，
在样本不足的集合上算触发率，得到的"不做"结论没有判别力。
统计日志里 `扇出检测拦截` 出现的次数
判定：
≤1 次 → D1/D2 不做（记为"已观测，不需根治"）
≥3 次 → 值得做 D1/D2
记录：把次数与判定写进本文件下方
- [ ] **D1**（仅在 D0 ≥3 次时执行）新增 `dw.dim_month`：
month_key 唯一，含 year_key / month_no
验收：`COUNT(*) = COUNT(DISTINCT month_key)`，且覆盖 ads_store_month 的全部月份
- [ ] **D2**（仅在 D1 执行后）重建元数据知识库，把 dim_month 纳入召回
验收：问「今年销售额」时 `recall_column` 结果中出现 dim_month
- [x] **D4** **决定不做**：从 `dim_date` 移除 `month_key`
理由：破坏性改动（影响所有既有 SQL），而收益仅是"少一种错误写法"。
在 D1 已有正确目标（dim_month）的前提下，移除列是多余的强制手段。
头部做法：**用 join 白名单/语义层约束写法，不改已有列。**

### 批次 E · 收尾

- [ ] **E1** 删除本文件 —— 条件是「除 D0–D2 外全部处理完毕，且 D4 已显式关闭」。
      D0–D2 若因观测不达标而关闭，同样计入"处理完毕"（需在文件里写明结论）。
      保留这一条的意义：清单不能永存，否则它会变成又一份"看起来在维护、
      实际没人看"的文档。
- [ ] **E2** 最终检查：pytest 全通过（条数以当时 `AGENTS.md` 为准）、
      探针七条 PASS、9 基线 passed、工作区干净

## 四、优先级与依赖

```
A（已完成）
↓
B1–B3  声明粒度（conf/grain.yaml）
↓
B4–B5  扇出检测接入 validate_sql
↓
C5  C13 进 quarantine ──┐
↓                     │
C4  移除容忍逻辑 ←───────┘（C4 必须在 B5 或 C5 之后）
↓
D（可选）
```

**顺序约束的由来**：C4 移除 `passed >= total - 1` 之后，C13 的扇出错误
（17/18）会让每次评测都 FAIL。B5 已能拦住该 SQL，或 C5 已把它记入
quarantine——两条路任选其一先走，C4 才不会把门禁变成永久红灯。

D 是根治手段但可延后——B 已经能挡住症状，D 只是让模型不再写出这种 SQL。

> **D 的特殊性**：它是唯一一个"做不做取决于数据"的批次。
> B（扇出检测）已经保证错误不会流到用户那里，D 只买"少一次重试"。
> 所以要先用 D0 测触发率，再决定投入——
> 这是头部对待技术债的方式：**用 telemetry 决定，不用直觉决定。**

## 五、待定

| # | 事项 | 选项 |
|---|---|---|
| 1 | 扇出检测是「拒绝执行」还是「警告并执行」 | 拒绝更安全；但可能误杀合法的多对多聚合 |
| 2 | 门禁三轮是否每次都跑 | 日常 `--runs 1`（约 4.5 分钟），归档前 `--runs 3`（约 13 分钟） |
| 3 | quarantine 中的用例是否计入准确率 | 不计入，但报告必须单独打印一行 |
| 4 | quarantine 里的用例是否阻塞归档 | 不阻塞，但归档说明里必须列出 |
| 5 | `D4`（从 dim_date 移除 month_key）是否做 | **已决定不做**（见批次 D）；破坏性改动，收益仅是"少一种错误写法" |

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
  查 conf/grain.yaml: 右表.unique
  若 连接键 ⊄ 右表.unique
    → 扇出警告，附两表 grain 说明
  若 右表 未在 grain.yaml 中声明
    → 同样警告（未声明的表不能假定唯一）
复合键特例：右表.unique = [a, b] 时，
  ON 只含 a → 非唯一 → 警告
  ON 同时含 a 与 b → 唯一 → 放行
```

> 判定只读 `conf/grain.yaml`，不查 `meta.column_info`——
> 后者每次重建都会被 truncate（见批次 B 开头的引用块）。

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
