# 主基线契约 · SQL 安全（只读拦截白名单）

> 本文档是**已合并的基线契约**，落地 project.md 约束 A1（SQL 只读）。所有 SQL 生成、校验、执行逻辑必须遵守。
> v2：新增第四道防线（辖域），A3 例外条款见 project.md。

## Purpose
SQL 安全 SHALL 保证只有只读语句能被送到数仓执行，
即使模型被诱导或输出被包裹，也在执行前被拦截或纠错。

## Requirements

### Requirement: 四道防线（纵深防御） [L0]
四道防线 SHALL 按顺序纵深拦截，任一道失效时仍有下一道兜底。

| 防线 | 位置 | 职责 |
|---|---|---|
| 1. 只读白名单 | `execute_sql` 节点 + `sql_utils.is_readonly_sql` | 拦截非 SELECT/WITH 的 SQL |
| 2. EXPLAIN 校验 | `validate_sql` 节点 + `dw.validate_sql` | 预演 SQL，校验语法/对象/权限，不真正执行 |
| 3. 只读账号 | dw 库连接 | 数据库层只读权限（应用层 + 数据库层双层保障） |
| 4. 辖域注入 | `inject_scope` + AST | 强制注入组织谓词；失败即拒绝 [status: 待实现（M1）] |

#### Scenario: 非只读语句被第一道拦截
- **WHEN** 待执行 SQL 不是 SELECT/WITH
- **THEN** `is_readonly_sql` 拦截，语句不进入执行

#### Scenario: 注入失败即拒绝
- **WHEN** 第四道防线无法完成辖域注入
- **THEN** 拒绝执行，不以"放行并记录"代替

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
