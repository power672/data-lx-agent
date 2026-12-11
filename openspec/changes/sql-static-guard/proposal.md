# Proposal

## Why

### 当前 SQL 校验只有一道正则白名单

`app/agent/sql_utils.py:13` 的只读判定，全部逻辑就是一次前缀匹配：

```python
_READONLY_PATTERN = re.compile(r"^\s*(SELECT|WITH)", re.IGNORECASE)
```

`is_readonly_sql()` 先剥 Markdown 围栏、去注释，然后 `_READONLY_PATTERN.match()`。
**只要前两个词是 SELECT/WITH 就放行，后面的内容一个字都不看。**

### 实测：7 条危险语句全部放行

用项目现有 `is_readonly_sql` 逐条跑（只读调用，未连库；2026-12-11，
对 `^\s*(SELECT|WITH)` 逐条验证）：

| 输入 | 现用正则 | 应为 | 真实风险 |
|---|---|---|---|
| `SELECT 1; DROP TABLE fact_order` | 放行 | 拒绝 | 多语句，可删表 |
| `WITH t AS (DELETE FROM fact_order) SELECT * FROM t` | 放行 | 拒绝 | 嵌套写，绕过前缀检查 |
| `SELECT * FROM fact_order INTO OUTFILE '/tmp/x.csv'` | 放行 | 拒绝 | 写文件，可导出全量数据 |
| `SELECT * FROM fact_order FOR UPDATE` | 放行 | 拒绝 | 加锁，影响线上写入 |
| `SELECT SLEEP(120)` | 放行 | 拒绝 | 挂起连接，拖垮服务 |
| `SELECT LOAD_FILE('/etc/passwd')` | 放行 | 拒绝 | 读服务器文件 |
| `SELECT * FROM mysql.user` | 放行 | 拒绝 | 跨库读系统表 |
| `(SELECT 1) UNION (SELECT 2)` | **误拦** | 放行 | 合法查询被拒（误伤） |

7 条危险输入全部放行，1 条合法查询被误拦——现用白名单不只是弱，
判断方向本身就不对。

一个只看前缀的正则，既漏（写操作藏在合法开头之后）又误伤（合法只读不以关键字开头），
两类错误方向相反，靠调正则不可能同时收掉——这是正则本身的表达力上限，不是写错了。

### 为什么现在必须收

M1 的 R09 要做**行级权限 AST 注入**（`03-迭代路线图与明细.md` §2）。注入的前提是
能把 SQL 解析成语法树、能定位表节点、能改 WHERE。也就是说 M1 一定会引入 AST 解析器。

如果此时校验仍然用正则、注入用 AST，就会出现**两套口径**：
AST 认得的语句正则可能拦，正则放行的语句 AST 未必敢注入。
一旦二者不一致，注入器遇到无法定位表节点的语句，就会走到"注入失败"分支——
按 P1 铁律那是**必须拒绝**的，等于把一条本该能答的问题变成拒绝。
两套口径越早统一越便宜。

### 上一轮实验已经证明可行性

已用 sqlglot 30.40.0 对 `eval/cases_chain.yaml` 的 gold SQL 做过实测：

- 13 条中 12 条可解析（C07 为 refused，无 gold_sql）
- 12/12 可注入 `JOIN dim_store + JOIN dim_org + path LIKE`，结果与原文**逐条一致**
- 非超管对照（`/HQ/R01/`）结果确实变化，说明限域真正生效

同一次实验也暴露了两个必须写进契约的坑：

1. **假成功**：CTE / 子查询 / 内联标量三种形态，注入器报"OK"但生成 SQL 执行报 1054/1064。
   根因是表节点在子查询里、JOIN 拼到了外层。→ 校验必须校验**执行路径**，不能只校验"我改成功了"。
2. **解析失败不可放行**：`INTO OUTFILE` 让 sqlglot 直接 `ParseError`。
   若解析失败时选择"退回正则、继续放行"，这条语句就漏了。→ 解析失败必须拒绝。

## What Changes

### 1. 新增静态守卫模块（拟 `app/agent/sql_guard.py`）

以 sqlglot（mysql 方言）为唯一判定依据，把"只读"从**前缀匹配**升级为**结构校验**：

| # | 规则 | 拦什么 | 依据 |
|---|---|---|---|
| G1 | `parse()` 必须成功 | 语法无法解析 → 拒 | `INTO OUTFILE` 即此类 |
| G2 | 语句数必须为 1 | `SELECT 1; DROP ...` → 拒 | 多语句栈式注入 |
| G3 | 顶层节点 ∈ {Select, Union, Subquery} | 顶层 Delete/Insert/Drop → 拒 | `WITH ... DELETE` |
| G4 | 全树不得含任何 DML/DDL 节点 | 子查询里藏写操作 → 拒 | 递归 `walk()` |
| G5 | 不得有 `INTO` / `FOR UPDATE` / `LOCK IN SHARE MODE` | 写文件、加锁 → 拒 | mysql 方言特性 |
| G6 | 不得出现 `SLEEP` / `BENCHMARK` / `LOAD_FILE` 等函数 | 拖库、读文件 → 拒 | 函数黑名单 |
| G7 | 所有 `Table` 必须 ∈ dw 表白名单 | `mysql.user` 等越库 → 拒 | 复用现有 `filter_table` 口径 |

G1 是**关键决策点**：解析失败一律拒绝，不退回正则兜底放行。
理由写在上面 Why 第 2 个坑——退回即漏洞。代价是极少数合法但 sqlglot 不认的写法会被误拦，
这个代价可以接受（宁可少答一条，不可多放一条）。

### 2. 三道防线重排，正则降级为快速预筛

`sql-security/spec.md` 现有"四道防线"顺序不动，但第 1 道内部拆成两级：

```
第 1 道（应用层只读）
  ├─ 1a 正则前缀预筛   ← 保留，只做便宜的先挡，不作为最终判定
  └─ 1b AST 结构校验   ← 新增，真正的判定依据（G1–G7）
```

保留 1a 不是冗余：它能在不解析的情况下挡掉大量明显非 SELECT 的输入，省一次 parse。
但**1a 通过不等于放行**，必须再过 1b。这样原有单测（13 例）不会全废，只补新例。

### 3. 把"解析失败即拒绝"写进基线

`sql-security/spec.md` 第 4 道防线（辖域注入）已有"注入失败即拒绝"的场景，
但**第 1 道没有对应条款**。本次补一条：静态守卫无法解析/无法判定时，拒绝执行。
这条与 P1 同构，也都是"失败关闭"（fail-closed）。

### 4. 单测

新增 `data-lx-agent/test_sql_guard.py`，覆盖：

- 上表 7 条危险语句 → 全部 `False`
- `(SELECT 1) UNION (SELECT 2)` → `True`（修掉现有误伤）
- 13 条 gold SQL 中 12 条（C07 无 gold）→ 全部 `True`（不误伤真实用例）
- CTE / 子查询 / 多语句 / 函数黑名单 → 各自正例反例

**需要先纠正一处基线虚账**：`sql-security/spec.md:81` 写着"清洗逻辑有单测覆盖（13 用例已验证）"，
但全仓（含 git 全历史）**不存在任何清洗单测文件**。所以本次不是"改到 13 条单测不退化"，
而是**第一次真正把这些用例写出来**，并同时把基线那条勾选修正为如实状态。

### 不做

- **不做辖域注入**：那是 M1b（R09 本体），本次只做静态判定，不碰 WHERE
- 不改 `validate_sql` 的 EXPLAIN 逻辑（第 2 道防线保持原样）
- 不改 SSE 字段、不改 13 条评测用例、不改 gold SQL
- 不做列级权限 / 指标白名单（M1 的 R10）
- 不引入新的 SQL 解析依赖之外的东西（sqlglot 已在实验阶段验证可用）

### 验收

- 上表 7 条危险语句 100% 拦截
- 13 条 gold SQL 中 12 条 100% 放行
- `parse` 失败的输入 100% 拦截（含 `INTO OUTFILE`）
- `test_sql_guard.py` 全绿，且为仓库中第一份清洗/守卫单测
- `check_contracts.py` 六条探针全过

## Risks

| 风险 | 说明 |
|---|---|
| 解析失败会误拦合法写法 | fail-closed 是有意选择：`INTO OUTFILE` 等危险写法本就不该放行，误拦的合法写法会返回可读错误而非静默通过 |