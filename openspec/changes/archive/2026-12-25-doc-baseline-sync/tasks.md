# Tasks

> **补记说明**：本变更是 2026-12-24 文档体检 B 批。下列 `[x]` 后附的是
> **已经核实的事实**（原文行号、实测数字、命令输出），不是计划。
> 凡事后发现判断错了的地方，都在条目里直说。

## 1. 建变更与逐条核对

- [x] 1.1 建 `openspec/changes/doc-baseline-sync/`，`.openspec.yaml` 只写
  `schema: spec-driven`，**不设 `skip_specs`**（本变更改的就是 specs）
  - 验证：`openspec validate doc-baseline-sync --strict` 通过，且未报
    「zero-delta change」——若设了 `skip_specs: true` 会直接跳过 spec 校验
- [x] 1.2 10 处逐条读原文，确认行号与原文措辞
  - 7 份基线全部 `openspec show <id> --type spec` 读过；行号与 `TEMP-doc-audit.md`
    登记的完全一致
- [x] 1.3 每条改动的「新文」都先回代码/数据核对，不照抄清单
  - 见 2.x 各条的证据

## 2. 逐条证据（10 处）

- [x] 2.1 `sse-protocol:35` sql 帧来源
  - 证据：`app/agent/nodes/plan_analysis.py` 三处 `writer({"sql": sql})`
    ——`:772`（outlier）/ `:850`（anomaly）/ `:882`（contribution）；
    三个模板函数 `build_outlier_sql:462` / `build_anomaly_sql:388` /
    `build_contribution_sql:340`
  - `graph.py:148-157`：`resolve_time → plan_analysis →（条件边）inject_scope`
    → 再 `validate_sql`，证实「不进 `generate_sql`，但仍在校验之前」
- [x] 2.2 `sse-protocol:62` clarify 前端降级
  - 证据：`frontend/src/components/MessageList.tsx:22` `function ClarifyNotice`；
    `:86` `{state.clarify && <ClarifyNotice clarify={state.clarify} />}`
  - 组件用 `indigo` 而非 `red`（源码注释：「让它在视觉上归到『助手在说话』一侧」），
    `clarify.dropped.length > 0` 时逐个渲染指标名
- [x] 2.3 `eval-contract:7` Purpose 条数
  - 证据：`yaml.safe_load(eval/cases_chain.yaml)` = 42 条；
    `category` → `chain: 37 / scope: 5`；`known_fail` 仅 C13
  - 同文件 `:23-25` 自陈「把条数写进契约会让它每轮扩容后立即过期」
- [x] 2.4 `metric-governance:144` 验收标准条数
  - 证据：`meta_config_chain.yaml` 载入 24 指标；`metric_info` 实测 17 启用 / 7 停用
  - 同文件 `:77` 已写「实际已变为 17 / 7（2026-12-16 停用了 yoy / sssg / closure_rate）」
- [x] 2.5 `metric-governance:208` dw 表数
  - 证据：`grep "CREATE TABLE" app/scripts/init_chain_tables.py` = **14 张**
    （ads_store_month / ads_store_week / dim_channel / dim_date / dim_member /
    dim_org / dim_product / dim_store / dws_store_cate_day / dws_store_day /
    fact_order / fact_order_line / fact_target / snapshot_inventory）
  - `meta_config_chain.yaml` 的 `tables:` = **10 条**，差的 4 张正是
    `fact_target` / `snapshot_inventory` / `ads_store_week` / `dws_store_cate_day`
- [x] 2.6 `org-scope-auth:79` 敏感级别承载位置
  - 证据：`app/agent/scope_columns.py:36` `COLUMN_SENSITIVITY = {`；
    `:48` `COLUMN_SENSITIVITY.get(...)` 是唯一读取点
  - `grep -rn "sensitivity" app/models/*.py` = **0 命中** → `meta.column_info` 无该列
- [x] 2.7 `org-scope-auth:149` 越权用例条数
  - 证据：`category: scope` 实测 5 条，ID = C14 / C15 / C16 / C17 / C18
  - 同文件 `:119-123` 已立过「形态数量是契约，用例数量不是……本契约不记录覆盖数」
- [x] 2.8 `query-api:72` 历史持久化位置
  - 证据：`app/services/query_service.py:408` `_load_chat_history` 的 docstring：
    「约束 S2：chat_history 唯一来源是 MySQL，不再调用 graph.aget_state」
  - `:196` 每轮调 `await self._load_chat_history(thread_id)`；
    `graph.py:202` `MemorySaver()` 是 `compile(checkpointer=...)` 的进程内存储
- [x] 2.9 `retrieval-contract:65` 门禁容差
  - 证据：`eval/run_eval.py:1036-1051` 门禁段：C07 先 `exit(2)`，再
    `guard = [r for r in records if not r.get('known_fail')]`，
    `if passed != total: exit(1)`；代码注释明写「原先的 `passed < total - 1`
    允许 1 条失败，与『三轮 ≥2 通过』的契约相反」
- [x] 2.10 `semantic-slots:52` 节点数
  - 证据：`grep -c "add_node(" app/agent/graph.py` = **18**；
    `graph-manifest.yaml` 节点数一致（`check_contracts` 探针③ 之外的
    `check_graph_manifest` 每次校验 18/18）

## 3. delta 写法

- [x] 3.1 7 份 delta 全部用 `## MODIFIED Requirements`，整条 Requirement
  连同全部 Scenario 一并贴出（不是只贴改动的几行）
  - 理由：schema 明写「MODIFIED MUST include full updated content」，
    「Using MODIFIED with partial content loses detail at archive time」
- [x] 3.2 Requirement 标题**逐字照抄**基线原文（含 `[L0]` / `[L1]` 标记）
  - 归档按标题匹配；标题错一个字就匹配不上（见 4.1 的反证）
- [x] 3.3 不改动的 Requirement 一律不写进 delta——避免整段覆盖
- [x] 3.4 删除条数的 4 处，都补了一句「当前值从哪读」，而不是留空
  - 只删不加会让读者失去唯一来源；删数字的同时必须指向 `eval/cases_chain.yaml`
    或 `roadmap/11`

## 4. 验收

- [x] 4.1 `openspec validate doc-baseline-sync`（普通模式）**通过，exit 0**
  - ⚠️ `--strict` **不通过（exit 1）**，原因只有 2 条 `>500 characters` 的 WARNING：
    `sse-protocol` 核心字段（`[L0]`）、`eval-contract` 用例集。
    **这是 MODIFIED 的既定代价，不是我引入的疏漏**：
    - 基线原文本身就超（核心字段正文 673 字符，delta 701；用例集 456 → 576）
    - schema 明写「Under MODIFIED, keep the existing requirement block whole;
      never split, trim or rewrite existing text just to meet the length」
    - 要消掉这两条 warning，只能拆分 Requirement——那是另一个变更，不在本批范围
  - 已尽的力量：用例集正文里我原本写了「42 条 = 37 + 5」的条数，**自查后删除**
    （它违反该条自己「不把条数写进契约」的原则），只留「以文件为唯一来源」，
    并把 42 挪进 Scenario 作核对锚点。核心字段正文只增了「模板命中」4 字与
    「plan_analysis（固定模板）」。
- [x] 4.2 `openspec validate --specs` 仍 **9 passed, 0 failed**
- [x] 4.3 **逐条反证**（实测，非推断）：
  - 把 `semantic-slots` delta 的标题改成 `### Requirement: 节点契约一致X`
  - 结果：**普通 validate 仍报 valid、exit 0**，只多一行
    `ℹ [INFO] ... MODIFIED failed for header "### Requirement: 节点契约一致X" - not found`
  - **这条必须记下来**：改错标题**不会**被 validate 拦住（连 strict 也不拦），
    只有 `archive` 才真的拒绝。所以「validate 通过」不能证明 delta 标题对得上。
  - 改回后 INFO 消失。
- [x] 4.4 `check_contracts` 七条 PASS（`[4/7]` 显示「1 个在途变更，均已完成」）
- [x] 4.5 `git status` 中 `openspec/specs/` 下 **0 个 M**（`git status --short openspec/specs/` 为空）

## 5. Purpose 那一处（唯一例外）

- [x] 5.1 **`eval-contract:7` 的 Purpose 无法用 delta 修 → 已直改**
  - 实测（隔离仓库复现）：delta 里写 `## Purpose` → archive 输出
    「⚠️ Warning: eval-contract - delta Purpose ignored; eval-contract already has
    one. Edit .../openspec/specs/eval-contract/spec.md directly to change it.」
    归档后主 spec 的 Purpose **一字未变**，而 `## MODIFIED Requirements` 正常合并。
  - `openspec validate` 对此**完全静默**（无 error、无 warning）——所以靠 validate
    发现不了这个坑。
  - 处置：Owner 批准直改该 1 行（`openspec/specs/eval-contract/spec.md:7`），
    三条理由与边界见 `proposal.md` 的「## 铁律例外」节。
  - 验证：`git diff -- openspec/specs/eval-contract/spec.md` 只有 1 行 `+`/1 行 `-`，
    相邻的 `## Purpose` 标题行与下一行「确保任何改动…」未动。

## Workflow follow-up

- 归档由 Owner 执行（`openspec archive doc-baseline-sync`），实现方不代跑。
- 归档后 `openspec/specs/` 下 7 份基线被合并，`openspec validate --specs` 仍须 9 passed。
- 归档后回填 `TEMP-doc-audit.md` 的 B 批 10 个复选框，并同步归档计数 59 → 60。
