## MODIFIED Requirements

### Requirement: 行级：辖域谓词 [L0]

行级辖域 SHALL 在 `generate_sql` 之后、`validate_sql` 之前，向每个涉及门店的表注入组织谓词。

> 本节指用户权限辖域（auth_scope），与问题中的业务范围（biz_scope，
> 由 resolve_org 解析、经 scope_hint 注入提示词）是两件事，不得混用。

任何查询必须包含组织谓词，形式固定：

```sql
<表>.store_id IN (SELECT store_id FROM dim_store WHERE org_id IN (<辖域节点集合>))
```

或等价的 `org_path LIKE '<path>%'`。

| 规则 | 说明 |
|---|---|
| 注入时机 | **`generate_sql` 之后、`validate_sql` 之前**；注入产出的 SQL 必须再经 `validate_sql` 校验（见下） |
| 注入失败 | 解析不出表/字段/无法确定关联路径 → **拒绝执行** |
| 多表 | 每个涉及门店的表都要注入，不得只注一张 |
| 无门店维度的表 | 若查询不涉及门店（如纯组织维度），按 `dim_org.path` 限定 |

**为什么在 `validate_sql` 之前注入**：

- 注入是唯一会**改写已生成 SQL** 的操作（改 WHERE、追加谓词）。
  `validate_sql` 是最后一道能看到完整 SQL 的关口，它校验的必须是**最终要执行的那条**；
  若先校验后注入，注入后的 SQL 从未被校验过。
- 注入引入的谓词自身也要过 EXPLAIN：`store_id IN (SELECT ... FROM dim_store ...)`、
  大集合切换的子查询形式、以及 `dim_org.path` 限定，都涉及新表与新的 JOIN 关系，
  可能语法错、对象不存在、权限不足或造成扇出。
- 实测（2026-12-24 评测 C43/C44）：注入 → `validate_sql` 扇出检测拦截 →
  `correct_sql` 改写 → 重新注入 → 重新校验通过 → 执行。
  **顺序反过来就查不出那个 JOIN 扇出。**

**纠错后必须重新注入**：`correct_sql` 改写 SQL 后回到 `inject_scope`（`graph.py` 的
`add_edge("correct_sql", "inject_scope")`），改写产物不得沿用上一轮的注入结果。

**禁止**：
- 用提示词代替注入（模型会忘、会被诱导）
- 注入失败时"放行并记录"——必须拒绝
- 把注入放到 `validate_sql` 之后（注入后的 SQL 将无任何校验覆盖）

#### Scenario: 注入失败即拒绝

- **WHEN** 解析不出关联路径或无法确定注入位置
- **THEN** 拒绝执行，不返回任何数据
- **AND** 置 `fatal_error` 并终止，不进入 `validate_sql`，不作降级放行

#### Scenario: 多表全注入

- **WHEN** 查询涉及多张含门店维度的表
- **THEN** 每张表都被注入组织谓词，不存在漏注的表

#### Scenario: 注入后的 SQL 必须再校验

- **GIVEN** 组织谓词已注入到 SQL
- **WHEN** 进入 `validate_sql`
- **THEN** 校验对象是**注入之后的那条 SQL**，注入引入的谓词（`store_id IN (...)`、
  `org_path LIKE ...`、相关 JOIN）一并接受 EXPLAIN 预演与扇出/不可加度量检测
- **AND** `correct_sql` 改写后回到 `inject_scope` 重新注入、再重新校验；
  不得复用改写前的校验结论，也不得跳过重新注入
- **AND** 注入使 SQL 无法通过校验时，走可重试的 `error` → `correct_sql` 路径，
  而非 `fatal_error`（注入本身成功、只是产物不合法，属可改写）
