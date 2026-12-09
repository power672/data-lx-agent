# 设计：基线升级 v2

> 决策依据：`roadmap/09` 的 D1–D5，已按建议全部采纳。
> 本文给出**可直接照做的改造清单**；WorkBuddy 按 `tasks.md` 执行，措辞不得改写。

---

## 1. 决策记录（已拍板）

| # | 决策 | 结论 | 理由 |
|---|---|---|---|
| D1 | 节点约束 | **改为 manifest 契约**，节点可加但必须登记 | 塞进现有节点会让单节点职责爆炸且不可测 |
| D2 | SSE 能否加字段 | **分 L0/L1**，L1 登记后可用 | 否则 `request_id`/辖域回显永远做不了 |
| D3 | 接口身份 | **加 `Authorization`**，服务端解出身份 | 前端传 scope 等于没有权限 |
| D4 | 旧 16 个 change | **v1 归档只读，v2 生效** | 历史不可改写 |
| D5 | 新基线数量 | **先立 2 份**（权限、口径） | 避免僵尸文档 |

---

## 2. 契约分级模型（贯穿全部 spec）

| 级别 | 含义 | 谁可以动 | 判定规则 |
|---|---|---|---|
| **L0** | 不可变 | 只有基线变更能改 | 删除/改名/改类型 = 破坏性，必须走 change |
| **L1** | 登记后可变 | 先写登记表，再实现 | 未登记即推 = 违规；前端必须忽略未知字段 |
| **L2** | 实现自由 | 实现方自定 | 但不得改变 L0/L1 的语义 |

**写法约定**：每份 spec 的每个契约块前标 `[L0]` / `[L1]` / `[L2]`。
没有标注的条款默认按 L1 处理。

---

## 3. 节点契约化（D1）

### 3.1 契约形态

新建代码资产 `app/agent/graph-manifest.yaml`（**B1 建，B0 不建**）：

```yaml
version: 1
nodes:
  - name: guard_intent
    reads: [query]
    writes: [blocked_reason]
    invariants: [入口节点, 不调用 LLM]
  - name: resolve_time
    reads: [query]
    writes: [time_range]
    invariants: [不调用 LLM, 只用服务端时钟]
order: [guard_intent, resolve_time, extract_keywords, recall_column, ...]
```

### 3.2 新约束（替换原"13 节点固定"）

> **约束 L6 · 工作流可预测**
> 工作流由 `graph-manifest.yaml` 声明；`graph.py` 的 `add_node` 集合必须与 manifest 的 `nodes` **完全一致**（数量与名称）。
> 节点可增删，但增删必须走变更并同步 manifest。
> **过渡期**（manifest 建立前）：以 `add_node` 为准，且**不得改动节点集合**。

### 3.3 为什么这不是放松约束

原约束管"数量"，新约束管"**声明与实现一致 + 顺序不变量**"。
前者能被合法违反（加节点就破），后者不能（不一致即 CI 失败）。

---

## 4. 身份与辖域（D3）

### 4.1 请求头

```
Authorization: Bearer <jwt>
```

JWT 载荷（服务端解出，前端不可伪造）：

| 字段 | 含义 |
|---|---|
| `sub` | user_id |
| `role` | 6 类角色之一 |
| `org_path` | 该用户可见的组织路径前缀，如 `/HQ/R01/` |
| `cols` | 可见列白名单（缺省 = 全部非敏感列） |

### 4.2 过渡期

B0 只定义契约，**不实现**。spec 标 `status: 待实现（M1）`。
M1 之前：请求头缺失不报错，但记录 `auth: absent` 日志；M1 起缺失 → 401。

### 4.3 辖域注入点

```
generate_sql → validate_sql（AST + EXPLAIN）→ inject_scope → execute_sql
```

- 注入失败 → 拒绝（不降级）。
- 列级裁剪在结果集投影阶段，不靠 prompt。

---

## 5. 改造清单（逐份，照抄）

### 5.1 `openspec/project.md`

**(a) 文首新增**

```markdown
> **版本：v2（2026-12）** 适用"万店连锁多角色问数"迭代。v1 条款对历史 change 仍有效，
> 冲突时以本版为准。变更依据：`openspec/changes/baseline-v2/`。
```

**(b) §1 新增"业务规模（v2）"小节**

```markdown
### 1.0 业务规模（v2）

自营 + 加盟混合的休闲零食连锁：总部—大区—省区—城市—门店五层组织，
门店规模按 `--stores` 参数化（演示档 100~2,000 家，生产参照 2.2 万家）。
数据为按公开经营口径校准的**缩比模拟数据**，不代表任何企业内部真实数据。
```

**(c) 约束 A3 追加一句**

```markdown
- **A3**：`dw` 库连接应使用**只读账号/只读会话**作为纵深防御（应用层白名单 + 数据库层只读权限双层保障）。
  > 例外：**离线建表与造数**脚本可使用 `db_dw_admin`（root），该账号不得出现在服务运行路径中。
```

**(d) 约束 D 整段替换** → 见本文 §3.2 的"约束 L6"文本。

**(e) 约束 E2 整段替换**

```markdown
- **E2**：响应字段分两级。`[L0]` `stage` / `sql` / `result` / `error` 四字段**不可删、不可改名、类型不可变**；
  `[L1]` 扩展字段必须先在 `openspec/specs/sse-protocol.md` 的登记表写入后方可推送。
  前端**必须忽略未知字段**。
```

**(f) 新增约束 L4 / L5 / K1**（插入到约束 A 之后）

```markdown
- **L4（辖域强制）**：任何数据查询必须注入组织辖域谓词（`org_path` 前缀）；
  注入失败或解析不出表/字段时**拒绝执行**，不得降级放行。
- **L5（口径唯一）**：指标只能取自 `meta_info.metric_info` 且 `enabled = true`；
  口径变更必须走 OpenSpec 变更，禁止在提示词或代码中硬编码口径。
- **K1（知识库幂等）**：知识库构建为清空重建，重复执行不产生重复数据。
```

> 全文把"五条铁律"改为"八条铁律"（L1–L7 + K1），并给出 A/E/K 旧编号与 L1–L7 的对照表。
> **注意**：K1 原先只写在 `AGENTS.md`，本次要收进 `project.md`，让"铁律"只有一个出处。

### 5.2 `openspec/specs/sse-protocol.md`

1. 标题下加版本行：`> 版本 v2：字段分级（L0/L1），新增登记表与"忽略未知字段"要求。`
2. "数据字段契约（4 个…）"改为：

```markdown
## [L0] 核心字段（4 个，平级互斥，每个 chunk 仅含其一）

（原表格内容不变，表头加 [L0] 标注）
```

3. 新增一节：

```markdown
## [L1] 扩展字段登记表

未登记即推送 = 违规。新增字段必须在此登记，并说明"谁消费、前端如何降级"。

| 字段 | 类型 | 含义 | 消费者 | 前端降级 | 状态 |
|---|---|---|---|---|---|
| （当前为空） | | | | | |

## [L2] 文案

`stage` 的具体中文文案属 L2，前端**不得**用文案做逻辑分支。
```

4. 验收标准加两条：`未知字段不得导致前端报错`、`登记表与后端推送字段一致`。

### 5.3 `openspec/specs/query-api.md`

1. 请求头新增：

```markdown
## [L0] 鉴权契约（status: 待实现 M1）

- 请求头 `Authorization: Bearer <jwt>`；载荷含 `sub / role / org_path / cols`。
- M1 之前：缺失不拦截，仅记录 `auth: absent`；M1 起缺失 → `401`。
```

2. 请求体表格加一行可选字段：

| `scope` | `string` | 否 | 调用方期望的辖域；服务端**必须校验其为身份辖域的子集**，越界即拒 |

3. 跨域契约整段替换：

```markdown
## [L2] 跨域（仅本地调试）

`allow_origins=["*"]` **仅限本地开发**。生产必须配置白名单；
该配置不属于对外契约，不得作为部署依据。
```

### 5.4 `openspec/specs/sql-security.md`

1. 三道防线表加第四行：

| 4. 辖域注入 | `inject_scope` + AST | 强制注入组织谓词；失败即拒绝 |

2. 验收标准加两条：`越权查询被拒绝或限域到本人辖域`、`注入失败不得放行`。
3. 文首加 `> v2：新增第四道防线（辖域），A3 例外条款见 project.md。`

### 5.5 `openspec/specs/conversation-storage.md`

1. 表契约改为：

```markdown
- `conversation`：`thread_id` 主键、`title`、`owner_id`（v2 新增）、`created_at`、`updated_at`
```

2. 新增归属契约：

```markdown
## [L0] 归属契约（status: 待实现 M1）

- 读取/删除必须校验 `owner_id` 与当前用户一致，否则 `404`（不返回 403，避免探测）。
- 历史数据 `owner_id` 为空时，仅允许同一 `thread_id` 的创建者访问；无法判定则视为不可访问。
```

3. 已知限制补一条：

```markdown
- `DECIMAL` 经 `default=str` 变字符串；前端 `isNumeric` 需将数字字符串视为度量，否则图表降级为表格。
```

---

## 6. 新增两份基线

见 `specs/org-scope-auth.md`、`specs/metric-governance.md`（本变更内为全文，归档时合并进 `openspec/specs/`）。

---

## 7. 兼容性与迁移

| 对象 | 影响 | 处理 |
|---|---|---|
| 现有代码 | 零改动 | B0 只改文档；`git status` 只应出现 `openspec/`、`AGENTS.md` |
| 历史 16 个 change | 验收话术与新基线不同 | 归档只读，不改写；v2 文首注明生效范围 |
| 前端 | 未知字段容错 | 作为 L0 要求写入 SSE 契约，前端后续补 |
| 评测 | 结果不应变化 | B0 结束跑一次基线，数值须与之前一致 |

---

## 8. 回滚

B0 是纯文档变更，回滚 = `git revert` 单个 commit。
不涉及数据迁移，无不可逆操作。

---

## 9. 验收（与 proposal 第 5 节一致，此处给命令）

```powershell
cd E:\学习\智数

# 1. 八条铁律
(Select-String -Path openspec\project.md -Pattern '^\- \*\*[LAEK]\d').Count   # ≥ 8

# 2. 新 spec 存在且含验收节
Test-Path openspec\specs\org-scope-auth.md, openspec\specs\metric-governance.md

# 3. 无"13 节点固定"（排除 archive）
Get-ChildItem openspec -Recurse -Filter *.md | Where-Object FullName -notmatch 'archive' |
  Select-String -Pattern '13 节点固定'

# 4. 无"不可增删"
Get-ChildItem openspec -Recurse -Filter *.md | Where-Object FullName -notmatch 'archive' |
  Select-String -Pattern '不可增删'

# 5. 分级标注
Get-ChildItem openspec\specs -Filter *.md | Select-String -Pattern '\[L0\]' | Measure-Object
```
