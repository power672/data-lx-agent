# Tasks · doc-fence-order

## 1. 核实（先做，决定写法）

- [x] 1.1 读 `app/agent/graph.py:175-199`，确认实际链：
      `generate_sql → inject_scope → validate_sql → execute_sql`，
      且 `correct_sql → inject_scope`（纠错后重新注入）
- [x] 1.2 读 `app/agent/nodes/validate_sql.py:50-89`，确认校验的构成：
      静态守卫（`parse_sql` / `assert_single_statement` / `assert_readonly` /
      `assert_no_dangerous_functions` / `assert_no_cartesian` / `ensure_limit`）
      → 扇出与不可加度量检测（`:75`，**放在 EXPLAIN 之前**，因为扇出是合法 SQL）
      → `dw_mysql_repository.validate_sql`（EXPLAIN，`:84`）
- [x] 1.3 读 `app/agent/nodes/execute_sql.py:39-51`，确认只读白名单位置：
      `is_readonly_sql` 在 `:40`（执行前），AST 复检在 `:45-49`
- [x] 1.4 grep `is_readonly_sql` 全仓调用点 → **只有 `execute_sql.py:40` 一处**，
      证明它不在链条最前
- [x] 1.5 grep 防线编号的外部引用 → 5 处（见 proposal「写法难点」表），
      且 `org-scope-auth:188` 与 `roadmap/09:127` 都称其为「第四道防线」
- [x] 1.6 确认两处 Requirement 的标题是 `spec_verifiers.yaml` 与 `L0_MAP` 的匹配键
      （`check_contracts.py:44` 的 `sql-security#四道防线`、
      `:841` 的 `anchor_title = "四道防线"`）→ **标题不得改**

## 2. 建变更（本变更的全部产出）

- [x] 2.1 `.openspec.yaml`：`schema: spec-driven`，**不写 `skip_specs`**
      （本变更改的就是基线，需要 delta 参与合并）
- [x] 2.2 `proposal.md`：背景、三条「实际顺序更安全」判据、
      「编号是身份/次序是次序」的写法论证、证据帧
- [x] 2.3 `tasks.md`（本文件）
- [x] 2.4 `specs/sql-security/spec.md`：`### Requirement: 四道防线（纵深防御） [L0]` 的 delta
  - 散文改写为「执行链 + 为什么注入在校验之前」
  - 表格加「主链次序」列，按 4→2→1→3 排序；编号列保留作身份
  - 「只读账号不参与应用层次序」「`is_readonly_sql` 只在 `execute_sql`」两点写明
  - Scenario「非只读语句被第一道拦截」：**保留名称**，正文改为说明
    最早拦截来自 `validate_sql` 的 `assert_readonly`，
    `execute_sql` 的白名单是执行前兜底
  - Scenario「注入失败即拒绝」：**保留名称**，正文补「注入失败置 `fatal_error`，
    不进入 `validate_sql`」
  - 新增 Scenario「注入后的 SQL 必须再校验」
- [x] 2.5 `specs/org-scope-auth/spec.md`：`### Requirement: 行级：辖域谓词 [L0]` 的 delta
  - `:42` 正文：`validate_sql` 之后 → **`generate_sql` 之后、`validate_sql` 之前**
  - `:57` 表格行「注入时机」同步改
  - 新增 Scenario「注入后的 SQL 必须再校验」
  - 两个原有 Scenario（注入失败即拒绝 / 多表全注入）保留名称

## 3. 校验与归档

- [x] 3.1 `openspec validate doc-fence-order --strict` → valid
- [x] 3.2 **反证**：把 delta 的 Requirement 标题改错一个字 → `validate` 仍 exit 0
      （只多一行 INFO），**`archive` 必须拒绝**；证明「validate 通过 ≠ 能归档」
- [x] 3.3 复原标题后 `openspec archive doc-fence-order -y`
- [x] 3.4 逐字读 archive 输出：`Totals: + 0, ~ 2, - 0, → 0`（2 处 MODIFIED）
- [x] 3.5 归档后 grep 主 spec 验证（见 §5）

## 4. 归档连带同步

- [x] 4.1 `AGENTS.md:96` 归档数 61 → 62、最近变更列表换成本变更
- [x] 4.2 `openspec/roadmap/README.md:66` 标题 61 → 62
- [x] 4.3 `openspec/roadmap/README.md:98` 阶段四 37 → 38
- [x] 4.4 `openspec/roadmap/README.md:140` 交叉校验式 `16 + 4 + 4 + 38 = 62`
- [x] 4.5 `openspec/roadmap/README.md` 阶段四列表新增 `doc-fence-order` 条目
- [x] 4.6 `openspec/roadmap/11-进度总览.md:276` 61 → 62 + 最近三个
- [x] 4.7 跑探针，确认⑥ 的「归档变更数」三处不再 FAIL

## 5. 验收

- [x] 5.1 `grep -rn "validate_sql\` 之后、\`execute_sql\` 之前" openspec/specs/` → 0 命中
- [x] 5.2 `grep "generate_sql\` 之后、\`validate_sql\` 之前" openspec/specs/org-scope-auth/spec.md` → 命中
- [x] 5.3 `grep "主链次序" openspec/specs/sql-security/spec.md` → 命中
- [x] 5.4 `grep "注入后的 SQL 必须再校验" openspec/specs/*/spec.md` → 2 处命中
- [x] 5.5 `grep "第三道防线\|第五道防线" openspec/specs/` → 0 命中（编号未新增）
- [x] 5.6 八条探针全 PASS + `--self-test` PASS
- [x] 5.7 `check_evidence.py --specs` 三态仍为 39 / 22 / 8 / 69（本次未动映射）
- [x] 5.8 后端 pytest 248 不变（未动代码，跑一遍确认）
- [x] 5.9 `git status --short`（只读）

## 留给 Owner 的决定（不是待办，是本变更的边界）

- **`roadmap/09-规范升级方案-v2.md:130` 的顺序图是错的**：它写
  `generate_sql → validate_sql（AST + EXPLAIN）→ inject_scope（强制谓词）→ execute_sql`，
  与代码相反。本变更**不动它**，理由：该文件是 2026-12 的**方案存档**
  （「规范升级方案 v2」），记录的是当时的设计意图，属「当时」叙述而非现状断言；
  探针⑧ 的黑名单也不收它。若要一并修正，需单独开变更，并先在 `roadmap/09` 头部
  补一句「本文是方案存档，执行顺序以两处基线为准」。
- **`sql-security:4` 的文件头注「v2：新增第四道防线（辖域）」不改**：
  编号未变，这句话仍然正确。
- **`spec_verifiers.yaml` 不改**：两条 Requirement 的标题与判据文件都没变，
  三态计数不变。若把「注入顺序」当成新判据，需要新写测试（当前无测试断言节点顺序，
  见该文件 `:619` 的自陈「不覆盖四道防线『按顺序』这件事」）——那是另一个变更。
