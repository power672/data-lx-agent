## ADDED Requirements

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