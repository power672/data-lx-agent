# 主基线契约 · SQL 安全（只读拦截白名单）

> 本文档是**已合并的基线契约**，落地 project.md 约束 A1（SQL 只读）。所有 SQL 生成、校验、执行逻辑必须遵守。
> v2：新增第四道防线（辖域），A3 例外条款见 project.md。

## [L0] 四道防线（纵深防御）

| 防线 | 位置 | 职责 |
|---|---|---|
| 1. 只读白名单 | `execute_sql` 节点 + `sql_utils.is_readonly_sql` | 拦截非 SELECT/WITH 的 SQL |
| 2. EXPLAIN 校验 | `validate_sql` 节点 + `dw.validate_sql` | 预演 SQL，校验语法/对象/权限，不真正执行 |
| 3. 只读账号 | dw 库连接 | 数据库层只读权限（应用层 + 数据库层双层保障） |
| 4. 辖域注入 | `inject_scope` + AST | 强制注入组织谓词；失败即拒绝 [status: 待实现（M1）] |

## SQL 清洗与提取契约（app/agent/sql_utils.py）

```python
strip_markdown_fence(sql)  # 剥离 ```sql ... ``` 包裹
strip_sql_comments(sql)    # 去 -- / # / /* */ 注释
extract_sql(raw)           # 提取纯净 SQL（定位 SELECT/WITH 截断前置废话）
is_readonly_sql(sql)       # 只读白名单校验
```

### 只读白名单正则

```python
re.match(r"^\s*(SELECT|WITH)", sql, re.IGNORECASE)
```

**清洗顺序**：先剥离 Markdown 代码块 → 去注释 → 再做前缀匹配。防止 LLM 前置废话、注释、代码块包裹导致误判。

## 拦截对象（命中即拒绝，绝不允许执行）

`INSERT / UPDATE / DELETE / DROP / TRUNCATE / ALTER / CREATE / GRANT / REPLACE` 及一切非 SELECT/WITH 语句。

## 校验失败处理

- `validate_sql` 失败 → `error = str(e)` → 条件路由 → `correct_sql`（重试上限 3 次）
- `execute_sql` 白名单拦截命中 → `raise ValueError`，进入 QueryService 兜底返回 error

## 验收标准（基线）

- [ ] 只读白名单拦截一切 DML/DDL
- [ ] Markdown 代码块 + 注释干扰场景下仍正确拦截
- [ ] EXPLAIN 预演不真正执行、不产生 IO
- [ ] 清洗逻辑有单测覆盖（13 用例已验证）
- [ ] 越权查询被拒绝或限域到本人辖域
- [ ] 注入失败不得放行
