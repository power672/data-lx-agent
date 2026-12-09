# 任务：基线升级 v2

> 执行者：WorkBuddy　评审：lead（我）
> 依据：`design.md` 的改造清单（§5）与两份新基线（`specs/`）。
> **总则：本变更只改文档。任何 `app/`、`frontend/` 下的改动都视为越界。**

---

## 禁止清单（违反任一条直接打回）

1. ❌ 改 `openspec/changes/archive/**`（历史只读）
2. ❌ 改任何业务代码
3. ❌ 改写 `design.md` 给出的措辞（可调整格式，不可改语义）
4. ❌ 自行增删铁律、自行调整编号
5. ❌ 把"待实现（M1）"改成"已实现"
6. ❌ 顺手"优化"其它 spec 段落

---

## T1 · 改造 `openspec/project.md`

**改哪里**：`openspec/project.md`
**怎么改**：按 `design.md` §5.1 的 (a)(b)(c)(d)(e)(f) 六处，逐处替换/插入
**别动**：§2 约束 A1/A2、约束 B 技术栈表、§3 目录结构
**验收**：
```powershell
(Select-String -Path openspec\project.md -Pattern '^\- \*\*[LAEK]\d').Count    # ≥ 8
Select-String -Path openspec\project.md -Pattern '13 节点固定'                  # 0 命中
Select-String -Path openspec\project.md -Pattern 'L6|L4|L5'                     # 各有命中
```
**证据**：三条命令原文 + 输出；改动片段前后各 10 行

---

## T2 · 改造 `openspec/specs/sse-protocol.md`

**改哪里**：同上文件
**怎么改**：§5.2 的 4 处（版本行、字段表加 `[L0]`、新增 L1 登记表与 L2 文案节、验收加两条）
**别动**：传输协议节（MIME/心跳/序列化）——那部分是对的
**验收**：
```powershell
Select-String -Path openspec\specs\sse-protocol.md -Pattern '\[L0\]|\[L1\]|\[L2\]'   # 三种都有
Select-String -Path openspec\specs\sse-protocol.md -Pattern '不可增删'                 # 0 命中
Select-String -Path openspec\specs\sse-protocol.md -Pattern '忽略未知字段'             # ≥1
```
**证据**：命令 + 输出；登记表所在段落原文

---

## T3 · 改造 `openspec/specs/query-api.md`

**改哪里**：同上文件
**怎么改**：§5.3 的三处（新增鉴权契约节、请求体加 `scope` 行、跨域整段替换为 L2 仅本地调试）
**别动**：请求体已有字段 `query`/`thread_id` 的类型与必填性
**验收**：
```powershell
Select-String -Path openspec\specs\query-api.md -Pattern 'Authorization'      # ≥1
Select-String -Path openspec\specs\query-api.md -Pattern '待实现（M1）'        # ≥1
Select-String -Path openspec\specs\query-api.md -Pattern '仅限本地开发'        # ≥1
```
**证据**：命令 + 输出；跨域段落替换前后对照

---

## T4 · 改造 `openspec/specs/sql-security.md`

**改哪里**：同上文件
**怎么改**：§5.4 的三处（第四道防线行、验收加两条、文首版本行）
**别动**：原有三道防线的描述与白名单正则
**验收**：
```powershell
Select-String -Path openspec\specs\sql-security.md -Pattern '辖域注入'        # ≥1
Select-String -Path openspec\specs\sql-security.md -Pattern '四道|第四道'      # ≥1
```
**证据**：命令 + 输出；防线表原文

---

## T5 · 改造 `openspec/specs/conversation-storage.md`

**改哪里**：同上文件
**怎么改**：§5.5 的三处（表契约加 `owner_id`、新增归属契约节、已知限制补 DECIMAL 条）
**别动**：读取契约（5 轮、唯一来源 MySQL）
**验收**：
```powershell
Select-String -Path openspec\specs\conversation-storage.md -Pattern 'owner_id'          # ≥2
Select-String -Path openspec\specs\conversation-storage.md -Pattern '归属契约'          # 1
Select-String -Path openspec\specs\conversation-storage.md -Pattern 'isNumeric'         # ≥1
```
**证据**：命令 + 输出

---

## T6 · 落地新基线 `org-scope-auth`

**改哪里**：新建 `openspec/specs/org-scope-auth.md`
**怎么改**：内容**原样**取 `openspec/changes/baseline-v2/specs/org-scope-auth.md`
**别动**：角色枚举、10 条越权用例、`status: 待实现（M1）`
**验收**：
```powershell
Test-Path openspec\specs\org-scope-auth.md
(Select-String -Path openspec\specs\org-scope-auth.md -Pattern '^\| \d+ \|').Count   # 10 条用例
```
**证据**：命令 + 输出；文件行数

---

## T7 · 落地新基线 `metric-governance`

**改哪里**：新建 `openspec/specs/metric-governance.md`
**怎么改**：内容原样取 `openspec/changes/baseline-v2/specs/metric-governance.md`
**别动**：20 启用 / 4 停用的数字；`disabled_reason` 要求
**验收**：
```powershell
Test-Path openspec\specs\metric-governance.md
Select-String -Path openspec\specs\metric-governance.md -Pattern 'enabled' | Measure-Object
```
**证据**：命令 + 输出

---

## T8 · 同步 `AGENTS.md`

**改哪里**：`AGENTS.md` 的「五条铁律」段与「当前状态」段
**怎么改**：
- 「五条铁律」改为「八条铁律」，编号与 project.md 一致（L1–L7 + K1）
- 「智能体图固定 13 节点」改为「节点集合以 `graph.py` 的 `add_node` 为准；B1 后以 `graph-manifest.yaml` 为准」
- 禁止清单第 1 条，从「改 SSE 字段名」改为「改 L0 字段名，或推送未登记的 L1 字段」
**别动**：开始前必读、工作流、目录速查、验证命令
**验收**：
```powershell
Select-String -Path AGENTS.md -Pattern '八条铁律'       # 1
Select-String -Path AGENTS.md -Pattern '13 节点'         # 0
Select-String -Path AGENTS.md -Pattern 'L0'              # ≥1
```
**证据**：命令 + 输出；改动段落对照

---

## T9 · 同步 `openspec/config.yaml`

**改哪里**：`context` 段
**怎么改**：把硬约束摘要与 project.md 对齐：
- 工作流一条改为"以 add_node / manifest 为准，顺序不变量固定"
- 增加"查询必须注入组织辖域（L4）""指标只能取 enabled（L5）"
- SSE 一条改为"L0 四字段不可删改，L1 需登记"
**别动**：`schema: spec-driven`、其它段落
**验收**：
```powershell
Select-String -Path openspec\config.yaml -Pattern '辖域' | Measure-Object
Select-String -Path openspec\config.yaml -Pattern '13 节点'     # 0
```
**证据**：命令 + 输出；config.yaml 的 context 全文

---

## T10 · 自查并交证据包（R1 修订版）

**怎么改**：不修改文件，只跑验收
**验收**（范围收窄：只扫基线文件；去掉评测项，改看 app/eval 零改动）：
```powershell
cd E:\学习\智数

# ① 只应出现文档改动（M0 未跟踪产物除外，见 D1）
git status --short

# ② 八条铁律
(Select-String -Path openspec\project.md -Pattern '^\- \*\*(A|P|E|K)\d').Count    # = 8

# ③ 残留表述：只扫基线文件，不扫提案/路线图
$baseline = @('openspec\project.md','openspec\config.yaml','AGENTS.md') +
            (Get-ChildItem openspec\specs -Filter *.md).FullName
Select-String -Path $baseline -Pattern '13 节点固定|不可增删|约束 L[4-7]'          # 0 命中

# ④ B0 前后一致性（不跑评测，见 D5）
git diff --stat -- data-lx-agent/app data-lx-agent/eval                           # 必须为空
```
**证据**：四条命令 + 原始输出。**任何一条没有输出，本变更不算完成。**

> 注：③ 必须用 `-Path $baseline` 形式。写成 `$baseline | Select-String -Pattern ...`
> 会把路径字符串当作输入文本检索，恒返回 0（假通过）。

---

## T11 · 修 query-api 旧验收项（D4）

**改哪里**：`openspec/specs/query-api.md` 末尾验收标准
**怎么改**：`- [ ] CORS 允许跨域，file:// 页面可访问` → `- [ ] 本地调试允许跨域；生产必须白名单（见跨域节 [L2]）`
**别动**：其它验收项
**验收**：
```powershell
Select-String -Path openspec\specs\query-api.md -Pattern 'CORS 允许跨域'    # 0
```
**证据**：命令 + 输出 + 替换前后两行

---

## T12 · project.md 编号改名（D6）

**改哪里**：`openspec/project.md`
**怎么改**（只改这五处，**不许全量重编号**）：
1. `- **L4（辖域强制）**` → `- **P1（辖域强制）**`
2. `- **L5（口径唯一）**` → `- **P2（口径唯一）**`
3. `### 约束 L6 · 工作流可预测` → `### 约束 D · 工作流可预测`
4. 第 54 行索引注里的 `约束 L6` → `约束 D`
5. 八条铁律索引表重排为 `A1/A2/A3/P1/P2/E2/E4/K1`
**别动**：铁律正文措辞；`约束 D` 的 manifest 内容
**验收**：
```powershell
Select-String -Path openspec\project.md -Pattern '约束 L[4-7]'                       # 0
(Select-String -Path openspec\project.md -Pattern '^\- \*\*(A|P|E|K)\d').Count        # 8
Select-String -Path openspec\project.md -Pattern 'P1|P2'                             # ≥4
```
**证据**：三条命令 + 输出

---

## T13 · AGENTS.md 与 config.yaml 同步编号（D6）

**改哪里**：`AGENTS.md` 八条铁律列表 + 工作流段；`openspec/config.yaml` context 段
**怎么改**：`L4` → `P1`，`L5` → `P2`；工作流一条写「以 `add_node` / `graph-manifest.yaml` 为准（约束 D）」
**别动**：其余条目
**验收**：
```powershell
Select-String -Path AGENTS.md,openspec\config.yaml -Pattern 'L4|L5'   # 0
Select-String -Path AGENTS.md -Pattern 'P1|P2'                        # ≥2
```
**证据**：命令 + 输出

---

## T14 · metric-governance 补分级标注（D8）

**改哪里**：`openspec/specs/metric-governance.md` + `changes/baseline-v2/specs/metric-governance.md`（保持逐字节一致）
**怎么改**：只加标注，不改文字——§1→`[L0]`、§2→`[L1]`、§3→`[L1]`、§4→`[L0]`、§5→`[L0]`
**别动**：任何正文措辞、数字（20/4）
**验收**：
```powershell
(Select-String -Path openspec\specs\metric-governance.md -Pattern '\[L0\]|\[L1\]').Count   # ≥5
(Get-Content openspec\specs\metric-governance.md).Count                                    # 与改前相差 ≤5
git diff --stat
```
**证据**：命令 + 输出 + `git diff --stat`

---

## T15 · 清理编号残留（R1-1 / R1-2 / R1-3，只改括注与标题）

**改哪里**：4 处 + 两份副本
1. `openspec/specs/org-scope-auth.md:3`　`约束 L4（辖域强制）` → `约束 P1（辖域强制）`
2. `openspec/specs/metric-governance.md:3`　`约束 L5（口径唯一）` → `约束 P2（口径唯一）`
3. `openspec/project.md:55`　`新增 L 段` → `新增 P 段（P1/P2）`
4. `openspec/project.md:64`　`### 约束 L · 辖域、口径与幂等（v2 新增）` → `### 约束 P · 辖域、口径与幂等（v2 新增）`

**同步**：`changes/baseline-v2/specs/` 两份同名文件保持一致（逐字节）
**别动**：正文措辞、八条铁律列表、`约束 D`
**验收**（必须带阳性对照；路径用 `-Path`，不用管道）：
```powershell
# ① 阳性对照（历史归档文件，不应被本次改动影响）
(Select-String -Path openspec\changes\archive\lingxi-agent\specs\t13-recall-layer.md -Pattern '约束 L[4-7]' | Measure-Object).Count   # ≥1

# ② 阴性断言
$files = @('openspec\project.md') + (Get-ChildItem openspec\specs -Filter *.md).FullName
(Select-String -Path $files -Pattern '约束 L[4-7]|新增 L 段' | Measure-Object).Count   # =0

# ③ 副本一致
foreach($f in 'org-scope-auth.md','metric-governance.md'){ (Get-FileHash "openspec\specs\$f").Hash -eq (Get-FileHash "openspec\changes\baseline-v2\specs\$f").Hash }
```
**证据**：三条命令 + 原始输出；行数用 `wc -l` / `ReadAllLines`，不用 `Get-Content`

---

## 完成定义（DoD）

| # | 条件 |
|---|---|
| 1 | T1–T15 全部完成且各自验收命令通过 |
| 2 | `git status` 显示**只改了文档** |
| 3 | 基线文件（project/config/AGENTS/specs）无残留「13 节点固定」「不可增删」 |
| 4 | 八条铁律在 project.md 与 AGENTS.md 编号一致（A1/A2/A3/P1/P2/E2/E4/K1） |
| 5 | 两份新 spec 已在 `openspec/specs/` |
| 6 | T10 证据包齐全 |
| 7 | `git diff` 显示 `app/` 与 `eval/` 零改动（D5 已裁定：评测在 M0 换模型后失效，转 TD-1，不再作 DoD） |
