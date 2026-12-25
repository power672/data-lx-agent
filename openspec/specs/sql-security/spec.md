# 主基线契约 · SQL 安全（只读拦截白名单）

> 本文档是**已合并的基线契约**，落地 project.md 约束 A1（SQL 只读）。所有 SQL 生成、校验、执行逻辑必须遵守。
> v2：新增第四道防线（辖域），A3 例外条款见 project.md。

## Purpose
SQL 安全 SHALL 保证只有只读语句能被送到数仓执行，
即使模型被诱导或输出被包裹，也在执行前被拦截或纠错。

## Requirements

### Requirement: 四道防线（纵深防御） [L0]

四道防线 SHALL 按实际执行次序纵深拦截，任一道失效时仍有下一道兜底。
执行链固定为 **`generate_sql` → `inject_scope` → `validate_sql` → `execute_sql`**（下述主链次序），
`correct_sql` 改写后 SHALL 回到 `inject_scope` 重新注入、再经 `validate_sql` 重新校验，
不得只改不改验。

**为什么注入在校验之前（顺序不可颠倒）**，三条判据：

1. `validate_sql` 是最后一道能看到完整 SQL 的关口，它校验的必须是**最终要执行的那条 SQL**。
   辖域注入是整条链上唯一会**改写已生成 SQL** 的操作（改 WHERE / 追加谓词）。
   若先校验后注入，注入后的 SQL **从未被任何人校验过**，校验结论上就留了一个口子。
2. 注入引入的谓词本身也要过校验。注入不是纯文本拼接，它引入新的 SQL 结构——
   `store_id IN (SELECT store_id FROM dim_store WHERE org_id IN (...))`、
   大集合切换时的子查询形式——涉及 `dim_store` / `dim_org` 等新表与新的 JOIN 关系，
   同样可能语法错、对象不存在、权限不足或造成扇出。只有注入在前，这些才被预演到。
3. 实测（2026-12-24 评测 C43/C44）：注入 → `validate_sql` 的扇出检测拦截 →
   `correct_sql` 改写 → 重新注入 → 重新校验通过 → 执行。
   那条 SQL 的扇出来自 `JOIN dim_org ON level、path`（`dim_org` 唯一键是 `org_id`），
   **顺序反过来就查不出这个扇出**——先校验的版本还没有注入谓词，
   注入拼上去之后扇出检测与 EXPLAIN 都不再看到它。

| 防线 | 位置 | 主链次序 | 职责 |
|---|---|---|---|
| 4. 辖域注入 | `inject_scope` + AST | 1 | 强制注入组织谓词；解析不出或注入失败即拒绝（置 `fatal_error`） |
| 2. EXPLAIN 校验 | `validate_sql` 节点 + `dw.validate_sql` | 2 | 静态守卫（单语句/只读/危险函数/笛卡尔积/补 LIMIT）→ 扇出与不可加度量检测 → EXPLAIN 预演，校验语法/对象/权限，不真正执行 |
| 1. 只读白名单 | `execute_sql` 节点 + `sql_utils.is_readonly_sql` | 3 | 执行前兜底：拦截非 SELECT/WITH 的 SQL（`is_readonly_sql` 全仓唯一调用点在此），随后做 AST 复检 |
| 3. 只读账号 | dw 库连接 | — | 数据库层只读权限（应用层 + 数据库层双层保障）。**不在应用层主链上**：它发生于 SQL 送达数据库之后，无「之前/之后」可言，故不列次序 |

> 编号 1/2/3/4 是**身份标识**，不是执行次序，全项目（含 `org-scope-auth`、`roadmap/09`）
> 以「第四道防线」指称辖域注入，编号不得重排。执行次序只看「主链次序」列。
>
> 关于「第一道」：最早拦下非只读语句的是**防线 2** 的 `validate_sql` 静态守卫
> （`assert_readonly`）；防线 1 的白名单在 `execute_sql`，属执行前兜底。
> 两道都拦，但**不是白名单先跑**——`is_readonly_sql` 在 `generate_sql` 阶段不调用。

#### Scenario: 非只读语句被第一道拦截

- **WHEN** 待执行 SQL 不是 SELECT/WITH
- **THEN** 语句不进入执行
- **AND** 最早拦截来自防线 2 `validate_sql` 的静态守卫 `assert_readonly(ast)`
  （`generate_sql` 只做 `extract_sql`，不做只读判断）
- **AND** 若语句绕过静态守卫到达执行阶段，防线 1 `execute_sql` 的
  `is_readonly_sql` 前缀白名单与随后的 AST 复检仍会拦截并抛 `ValueError`，
  不会真正执行

#### Scenario: 注入失败即拒绝

- **WHEN** 第四道防线无法完成辖域注入（解析不出表/字段/无法确定关联路径，或辖域为空）
- **THEN** 拒绝执行，不以"放行并记录"代替
- **AND** 置 `fatal_error` 并终止，**不进入 `validate_sql`**——
  注入失败是致命错误，不得被后续节点清除，也不得降级为可重试的 `error`

#### Scenario: 注入后的 SQL 必须再校验

- **GIVEN** SQL 已通过 `inject_scope` 注入了组织谓词
- **WHEN** 进入 `validate_sql`
- **THEN** 校验对象必须是**注入之后的那条 SQL**，含注入引入的谓词，
  且扇出/不可加度量检测与 EXPLAIN 均作用于该版本
- **AND** `correct_sql` 改写 SQL 后 SHALL 重新回到 `inject_scope` 注入、
  再重新进入 `validate_sql` 校验；不得复用改写前的校验结论
- **AND** 若校验失败进入纠错，纠错产物同样重新走「注入 → 校验」全流程，
  不得因「上次校验过」而跳过
- **AND** 禁止把校验放在注入之前：那样注入后的 SQL 无任何校验覆盖，
  注入引入的谓词也过不了 EXPLAIN

### Requirement: SQL 清洗与提取契约（app/agent/sql_utils.py）
清洗与提取 SHALL 先剥离 Markdown 代码块、再去注释，最后做前缀匹配。

```python
strip_markdown_fence(sql)  # 剥离 ```sql ... ``` 包裹
strip_sql_comments(sql)    # 去 -- / # / /* */ 注释
extract_sql(raw)           # 提取纯净 SQL（定位 SELECT/WITH 截断前置废话）
is_readonly_sql(sql)       # 只读白名单校验
```

**只读白名单正则**

```python
re.match(r"^\s*(SELECT|WITH)", sql, re.IGNORECASE)
```

**清洗顺序**：先剥离 Markdown 代码块 → 去注释 → 再做前缀匹配。防止 LLM 前置废话、注释、代码块包裹导致误判。

#### Scenario: 代码块与注释干扰
- **WHEN** 模型输出带 ```sql 包裹或前置 `--` 注释
- **THEN** 清洗后仍按同一正则判定，非只读语句照样被拦截

### Requirement: 拦截对象（命中即拒绝，绝不允许执行）
拦截对象 SHALL 覆盖一切非 SELECT/WITH 语句，命中即拒绝且不生成可执行语句。

`INSERT / UPDATE / DELETE / DROP / TRUNCATE / ALTER / CREATE / GRANT / REPLACE` 及一切非 SELECT/WITH 语句。

#### Scenario: 写意图被拒
- **WHEN** 生成 SQL 含 DELETE / UPDATE / DROP 等写操作
- **THEN** 拒绝执行，不产生任何写库动作

### Requirement: 校验失败处理
校验失败处理 SHALL 走纠错回环并限制重试次数，白名单拦截则直接抛错。

- `validate_sql` 失败 → `error = str(e)` → 条件路由 → `correct_sql`（重试上限 3 次）
- `execute_sql` 白名单拦截命中 → `raise ValueError`，进入 QueryService 兜底返回 error

#### Scenario: 校验失败进纠错
- **WHEN** `validate_sql` 报错
- **THEN** 路由到 `correct_sql`，最多重试 3 次

#### Scenario: 白名单命中抛错
- **WHEN** 执行阶段命中只读白名单拦截
- **THEN** `raise ValueError`，由 QueryService 兜底返回 error

### Requirement: 验收标准（基线）
验收标准 SHALL 由下列 6 条构成。

- [ ] 只读白名单拦截一切 DML/DDL
- [ ] Markdown 代码块 + 注释干扰场景下仍正确拦截
- [ ] EXPLAIN 预演不真正执行、不产生 IO
- [ ] 清洗逻辑有单测覆盖
- [ ] 越权查询被拒绝或限域到本人辖域
- [ ] 注入失败不得放行

#### Scenario: 六项逐条可验
- **WHEN** 执行基线验收
- **THEN** 上列 6 条逐条可复现，缺一条即未达标

### Requirement: AST 静态校验
SQL 执行前 SHALL 解析为 AST 并校验语句类型，不得只做前缀匹配。

#### Scenario: 嵌套写语句被拒
- **WHEN** SQL 形如 `WITH t AS (DELETE FROM fact_order) SELECT * FROM t`
- **THEN** 拒绝执行并返回可读原因

#### Scenario: 多语句被拒
- **WHEN** SQL 含分号分隔的多条语句
- **THEN** 拒绝执行

#### Scenario: 解析失败即拒
- **WHEN** SQL 无法被解析（如含 `INTO OUTFILE`）
- **THEN** 拒绝执行，不得降级放行

#### Scenario: 合法只读不被误拦
- **WHEN** SQL 形如 `(SELECT 1) UNION (SELECT 2)`
- **THEN** 通过校验

### Requirement: 行数上限
明细类查询 SHALL 有行数上限，缺省由系统追加 1000。

#### Scenario: 明细查询自动追加
- **WHEN** 查询无 LIMIT 且非纯聚合
- **THEN** 系统追加 `LIMIT 1000`

#### Scenario: 纯聚合不追加
- **WHEN** 查询为 SUM/COUNT 且无 GROUP BY
- **THEN** 不追加 LIMIT

### Requirement: 笛卡尔积拦截
JOIN SHALL 带 ON 条件；FROM 不得出现逗号分隔的隐式连接。

#### Scenario: JOIN 缺 ON
- **WHEN** 任一 JOIN 没有 ON 子句
- **THEN** 拒绝执行

#### Scenario: 逗号隐式连接
- **WHEN** FROM 中出现 `a, b` 形式
- **THEN** 拒绝执行

### Requirement: 查询超时
数仓查询 SHALL 有 60 秒服务端超时，避免失控查询长期占用连接。

#### Scenario: 超时返回错误
- **WHEN** 查询执行超过 60 秒
- **THEN** 中止并返回 error 事件，不返回 HTTP 500
