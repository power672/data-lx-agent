## MODIFIED Requirements

### Requirement: 四道防线（纵深防御） [L0]
四道防线 SHALL 按顺序纵深拦截，任一道失效时仍有下一道兜底。

| 防线 | 位置 | 职责 |
|---|---|---|
| 1. 只读白名单 | `execute_sql` 节点 + `sql_utils.is_readonly_sql` | 拦截非 SELECT/WITH 的 SQL |
| 2. EXPLAIN 校验 | `validate_sql` 节点 + `dw.validate_sql` | 预演 SQL，校验语法/对象/权限，不真正执行 |
| 3. 只读账号 | dw 库连接 | 数据库层只读权限（应用层 + 数据库层双层保障） |
| 4. 辖域注入 | `inject_scope` + AST | 强制注入组织谓词；失败即拒绝 |

#### Scenario: 非只读语句被第一道拦截
- **WHEN** 待执行 SQL 不是 SELECT/WITH
- **THEN** `is_readonly_sql` 拦截，语句不进入执行

#### Scenario: 注入失败即拒绝
- **WHEN** 第四道防线无法完成辖域注入
- **THEN** 拒绝执行，不以"放行并记录"代替
