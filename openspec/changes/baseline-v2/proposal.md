# 提案：基线升级 v2（baseline-v2）

> 状态：待评审
> 上游：`openspec/roadmap/09-规范升级方案-v2.md`
> 本变更**只改规范文档，不改任何业务代码**。

---

## 1. 为什么现在做

项目从"5 大区 / 16 店 / 5000 单"的演示，转向"万店连锁 + 多角色 + 周月年口径"的迭代。
现有基线（`project.md` + 4 份 specs）只约束了"**不能写**"，没有约束"**谁能看、口径哪版、改了什么**"——而这三件正是本次迭代的核心。

8 处失配中有 3 处是硬冲突，会让后续每个变更都处在"要么违规、要么改文档"的两难：

| 冲突 | 后果 |
|---|---|
| 13 节点写死 | 加时间解析/辖域注入节点即违规 |
| SSE「不可增删」与「可登记新增」自相矛盾 | 加字段无法判定是否合规 |
| 技术栈锁定未含 OLAP | M5 一开工就违规 |

**结论：先升级基线，再动代码。** 否则后面每个 change 都在改图纸。

---

## 2. 做什么

### 2.1 改造（5 份）

| 文件 | 改造要点 |
|---|---|
| `openspec/project.md` | 重写边界（万店连锁）；约束 D 由"13 节点"改为"manifest 一致"；铁律 5 → 8（L1–L7 + K1） |
| `openspec/specs/sse-protocol.md` | 4 字段标 L0；新增 L1 登记表；前端必须忽略未知字段 |
| `openspec/specs/query-api.md` | 加 `Authorization`；CORS 从"契约"降为"本地调试"；增加辖域回显 |
| `openspec/specs/sql-security.md` | 三道防线 → 四道（+ 辖域注入）；A3 补"root 仅离线造数" |
| `openspec/specs/conversation-storage.md` | `conversation` 加 `owner_id`；读取/删除校验归属；补 DECIMAL 序列化规则 |

### 2.2 新增（2 份，D5 建议的"先立当下会用的"）

| 文件 | 内容 |
|---|---|
| `openspec/specs/org-scope-auth.md` | 6 类角色 / 组织树 / 行-列-指标三级可见性 / 越权用例 |
| `openspec/specs/metric-governance.md` | 指标唯一来源、版本、`enabled` 规则、变更流程 |

### 2.3 同步（2 处）

| 文件 | 同步内容 |
|---|---|
| `AGENTS.md` | 五条铁律 → 七条；13 节点表述 → manifest 表述 |
| `openspec/config.yaml` | context 段的硬约束摘要与 project.md 对齐 |

---

## 3. 不做什么

- ❌ 不改任何业务代码（`app/**`、`frontend/**`）
- ❌ 不改历史 `openspec/changes/archive/**`（历史只读）
- ❌ 不引入 OLAP（技术栈解冻属 B2，另行提案）
- ❌ 不立 `time-semantics` / `eval-contract`（随 M2 / M6）
- ❌ 不实现鉴权（M1 才实现，本次只定义契约）

---

## 4. 影响面

| 维度 | 影响 |
|---|---|
| 破坏性 | `query-api` 增加鉴权要求；`conversation` 增加归属字段 |
| 向后兼容 | SSE 只做"只增不改"分级；`sql-security` 只加防线 |
| 对现有代码 | **零改动**。B0 结束时 `pytest`/`E2E` 结果应与之前完全一致 |
| 对后续变更 | 引用新基线；B3/B1/B2 按新表述解冻 |

### 过渡期条款（关键）

B0 完成后，**未实现的能力以"未启用"标注**，而不是删掉契约：

| 契约 | B0 之后的状态 |
|---|---|
| 鉴权 | 契约已定义，实现未启用 → spec 标 `status: 待实现（M1）` |
| 辖域注入 | 同上 |
| 归属校验 | 同上 |
| SSE 扩展字段 | 登记表为空，L0 生效 |
| 节点 manifest | 文件未建 → 过渡期以 `add_node` 为准且**不得改动节点集合** |

> 这样写的好处：契约先立、实现后到，中间不会出现"文档说必须有、代码却没有"的假合规。

---

## 5. 验收标准

| # | 检查 | 命令 |
|---|---|---|
| 1 | 八条铁律在 `project.md` 与 `AGENTS.md` 一致 | `Select-String -Pattern '^### 约束 L[1-7]|^\- \*\*K1'` 计数 = 8 |
| 2 | 两份新 spec 存在且含"验收标准"节 | `Test-Path` + `Select-String '验收标准'` |
| 3 | 全文无"13 节点固定"（archive 除外） | `Select-String -Pattern '13 节点' --exclude archive` |
| 4 | 无"不可增删"表述 | `Select-String -Pattern '不可增删'` |
| 5 | 每份 spec 标了 L0/L1/L2 | `Select-String -Pattern 'L0|L1|L2'` |
| 6 | 业务代码零改动 | `git status --short` 仅含 `openspec/` 与 `AGENTS.md` |
| 7 | 评测基线未变 | 跑 `eval/run_eval.py`，结果与 B0 前一致 |

---

## 6. 风险

| 风险 | 对冲 |
|---|---|
| 契约先立、实现滞后被误读为"已完成" | 过渡期条款 + `status: 待实现` 标注 |
| 历史 change 的验收话术与新基线冲突 | 历史归档只读，不改写；新基线在文首注明"v2 起生效" |
| 文档改动引发连锁（AGENTS/config/README 三处） | tasks 里逐条列出，验收用 grep 计数 |
