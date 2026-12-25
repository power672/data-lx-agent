## MODIFIED Requirements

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
