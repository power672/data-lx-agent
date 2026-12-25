## 说明

本变更修的是两份基线里的**同一处陈述**：四道防线的执行顺序。

基线写的是「EXPLAIN 校验 → … → 辖域注入」，实际执行顺序是
`generate_sql → inject_scope → validate_sql → execute_sql`（**注入在校验之前**）。

这不只是「文档没跟上代码」。按下面三条判据，**实际顺序更安全**——
把文档改成实际顺序，同时把「为什么是这个顺序」写进契约，
防止下一次有人为了「让文档和旧表格一致」而把代码改回去。

不新增能力、不改 `app/` 任何代码（`graph.py:181-199` 的顺序是对的）。

## Why

### 现象

`openspec/specs/sql-security/spec.md:13` 与 `openspec/specs/sql-security/spec.md:15-20` 的表格，
以及 `openspec/specs/org-scope-auth/spec.md:42` 与 `:57`，
都把「EXPLAIN 校验」排在「辖域注入」之前。

实现（`app/agent/graph.py:181-199`）：

```python
graph_builder.add_edge("generate_sql", "inject_scope")
graph_builder.add_conditional_edges("inject_scope", route_on_fatal, {"end": END, "next": "validate_sql"})
graph_builder.add_conditional_edges("validate_sql", decide_next_node, {...})
graph_builder.add_edge("correct_sql", "inject_scope")   # 纠错循环也重新注入
graph_builder.add_edge("execute_sql", END)
```

即：`generate_sql → inject_scope → validate_sql → execute_sql`，
且 `correct_sql` 之后**重新回到 `inject_scope`**（改写后的 SQL 必须重新注入，再重新校验）。

### 判据：为什么实际顺序更安全

这不是「两种都对，随便选一个」，实际顺序在三个点上严格更好：

**其一：`validate_sql` 校验的必须是「最终要执行的那条 SQL」。**

`validate_sql` 是最后一道能看到完整 SQL 的关口。若先校验后注入，
注入发生在它之后——**注入后的 SQL 从未被任何人校验过**。
而注入恰好会改 WHERE 子句（拼接 `store_id IN (...)` 或 `path LIKE`），
这是整条链上唯一一处会**改写已校验 SQL** 的操作。
把它放在校验之后，等于在校验结论上撕开一个口子。

**其二：注入引入的谓词本身也要过 EXPLAIN。**

注入不是文本拼接完就完事，它引入的是新的 SQL 结构：
`store_id IN (SELECT store_id FROM dim_store WHERE org_id IN (...))` 这种子查询，
以及大集合切换时的 `IN (SELECT ...)` 形式（见 `org-scope-auth:237-239`）。
这些谓词涉及 `dim_store` / `dim_org` 两张新表、新的 JOIN 关系——
它们同样可能语法错、对象不存在、权限不足、或者造成扇出。
只有把注入放在校验之前，这些谓词才会被 EXPLAIN 预演到。

**其三：实测证据——顺序反过来就查不出那个 JOIN 扇出。**

2026-12-24 的评测日志（`logs/app.log`，`eval-C43-r0`）里有完整闭环：

```
inject_scope:149  inject_scope：注入 1 处（stores=100，形式=字面量）
validate_sql:65   明细查询补 LIMIT 1000：... WHERE a.month_key = '2026-11' AND a.store_id IN ('S00001', ... 'S00100')
validate_sql:77   扇出/不可加度量拦截：扇出风险：JOIN dim_org ON level、path 会放大结果——level、path 不是 dim_org 的唯一键
correct_sql:66    修正后的 SQL 语句：
inject_scope:149  inject_scope：注入 1 处（stores=100，形式=字面量）      ← 改写后重新注入
validate_sql:65   明细查询补 LIMIT 1000：WITH base AS (...)                 ← 已改为子查询取 region_name
validate_sql:85   SQL 验证正确：WITH base AS (...)
execute_sql:84    执行 SQL 结果：[{'门店': '温州步行街店', '所属组': '华东', ...}]
```

那条 SQL 的扇出来自 `JOIN dim_org ON level、path`——`dim_org` 的唯一键是 `org_id`，
JOIN 在 `level`/`path` 上会把每个门店放大成多行。
这个 JOIN 是**模型生成的原始 SQL 就有的**，不是注入加的；
但**只有校验发生在注入之后**，`validate_sql` 看到的才是「带注入谓词的完整 SQL」，
扇出检测（`validate_sql.py:75` 的 `detect_fanout(new_sql)`）才会作用在真实执行形态上。
顺序反过来（先校验、后注入），这里校验的是没有 `store_id IN (...)` 的版本，
随后注入拼上去，扇出检测与 EXPLAIN 都没再看到它。

### 写法难点：编号是身份，次序是次序，两者必须分开

最省事的「改顺序」是把表格行上下对调。但这里不能这么做，原因有三层：

**其一：防线编号是外部引用键，不是执行次序。**

编号 `1/2/3/4` 在四处被当**名字**引用：

| 位置 | 原文 |
|---|---|
| `specs/sql-security/spec.md:4` | 「v2：新增**第四道防线**（辖域）」 |
| `specs/sql-security/spec.md:22` | `#### Scenario: 非只读语句被**第一道**拦截` |
| `specs/sql-security/spec.md:27` | 「**第四道防线**无法完成辖域注入」 |
| `specs/org-scope-auth/spec.md:188` | 「`sql-security.md` 是本契约的"**第四道防线**"的定义来源」 |
| `roadmap/09-规范升级方案-v2.md:127` | 「5.3 辖域注入点（**第四道防线**）」 |

而且 `Scenario` 名受 `openspec` 硬约束**不能改**（MODIFIED 块里改名 = 丢弃该 Scenario，
`archive` 会拒绝：`MODIFIED "…" omits scenario(s) the current spec still has`）。

所以编号只能保留为**身份标识**，执行次序另开一列「主链次序」表达。
这样「第四道防线」仍指同一个东西，而「它排第一」由新列说清。

**其二：`is_readonly_sql` 只在 `execute_sql` 里调，它不在链条最前。**

原以为「四项按实际次序重排 = 1 只读白名单 → 2 注入 → 3 校验 → 4 只读账号」。
核实代码后发现不成立：

```
app/agent/nodes/execute_sql.py:40   if not is_readonly_sql(sql):   ← 全仓唯一调用点
```

`generate_sql` 只做 `extract_sql`（剥 Markdown + 前置废话），不做只读判断。
所以「只读白名单」是**执行前的最后一道**，不是最早那道；
最早拦下非只读语句的其实是 `validate_sql.py:54` 的 `assert_readonly(ast)`（属防线 2）。

这一条必须在契约里写明，否则「第一道拦截」这句话会被继续误读成「最先执行」。

**其三：只读账号根本不参与应用层顺序。**

防线 3 是 dw 库连接的数据库权限，发生在 SQL 已送到数据库之后，
它既不在 `graph.py` 的节点链上，也没有「之前/之后」可言。
把它排进次序里只能编一个假序号。

## What Changes

| # | 文件 | 改动 |
|---|---|---|
| 1 | `specs/sql-security/spec.md` | delta：`### Requirement: 四道防线（纵深防御） [L0]` 整条重写——散文写清执行链与「为什么注入在校验之前」；防线表**加一列「主链次序」**并按其排序（4 注入 → 2 校验 → 1 白名单 → 3 只读账号），编号列保留作身份；两个原有 Scenario 保留原名称、只改正文；新增 Scenario「注入后的 SQL 必须再校验」 |
| 2 | `specs/org-scope-auth/spec.md` | delta：`### Requirement: 行级：辖域谓词 [L0]` 整条重写——`:42` 正文与 `:57` 表格行都改成「`generate_sql` 之后、`validate_sql` 之前」并注明注入后必须再校验；两个原有 Scenario 保留原名称、只改正文；新增 Scenario「注入后的 SQL 必须再校验」 |

**标题一字不改**：`sql-security#四道防线（纵深防御） [L0]` 与
`org-scope-auth#行级：辖域谓词 [L0]` 是 `spec_verifiers.yaml` 与 `probe_l0` 的匹配键，
改标题会让映射落空（`L0_MAP` 锚点是 `sql-security` / `四道防线`）。

**不改**：`app/agent/graph.py:181-199` 的顺序是对的，不动一行代码。

## 为什么是「改契约」而不是「改代码让契约成立」

反过来做也能让两边一致：把 `graph.py` 改成 `validate_sql → inject_scope`。
本变更明确不做，理由是上面三条判据——那样会主动制造一个「注入后的 SQL 无人校验」的缺口。
契约的职责是记录**这个项目认定正确的做法**及其理由，不是记录此刻代码恰好长什么样。
旧表格描述的是一条更弱的安全链，本次把它升级为实际（且更强）的那条。

## 影响

- 两份基线各改 1 条 Requirement，均带新增 Scenario；
- `spec_verifiers.yaml` **不需要改**：这两条 Requirement 的标题、key、判据文件都没变，
  三态计数（MAPPED 39 / no_machine_check 22 / UNMAPPED 8 / 合计 69）保持不变；
- 八条探针中，探针⑥ 的 14 组数字全不涉及防线顺序，预期零影响；
  归档后 `archive` 目录数 61 → 62，会触发探针⑥ 的「归档变更数」三处 FAIL——需同步文档。
