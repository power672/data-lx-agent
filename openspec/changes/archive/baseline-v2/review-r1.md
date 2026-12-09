# 评审记录 R1：baseline-v2

> 评审人：lead（设计方）　时间：2026-12-09
> 结论：**部分通过** —— T1/T2/T3/T5/T6/T7/T8/T9 事实成立；T4 证据格式有误但内容有效；T10 报出的 D1–D8 全部受理，其中 **D6 是我的设计缺陷**。
> 本文件覆盖 `tasks.md` 的 T7 措辞、T10 验收命令、DoD 第 7 条。

---

## 1. 独立核验（不看汇报，看文件）

| 检查 | 汇报 | 我的实测 | 判定 |
|---|---|---|---|
| 铁律条目计数 | 8 | `^\- \*\*[LAEK]\d` = **8** | ✅ |
| `L4` / `L5` 存在 | 各 2 | 各 **2** | ✅（但编号要改，见 D6） |
| `L6` 存在 | 2 | **2**（`:54` 索引注、`:97` 标题，非粗体） | ✅ 计数属实 |
| SSE `[L0][L1][L2]` | 各 1 | 各 **1** | ✅ |
| 「不可增删」残留 | 0 | **0** | ✅ |
| 「忽略未知字段」 | 2 | **2** | ✅ |
| query-api 鉴权三件 | 各 1 | 各 **1** | ✅ |
| query-api 旧验收项 | 未改 | 「CORS 允许跨域」仍 **1** 处 | ❌ D4 成立 |
| sql-security 辖域 | 3 | **3** | ✅ |
| owner_id | 3 | **3** | ✅ |
| AGENTS 八条 / 13 节点 | 1 / 0 | **1 / 0** | ✅ |
| config 辖域 / 13 节点 | 1 / 0 | **1 / 0** | ✅ |
| 新增 2 份 spec 与变更内一致 | 逐字节 | 哈希 **一致**（78 / 94 行） | ✅ |

**关于 T4**：你写的 ``` `四道	第四道=2` ``` 是命令与输出粘连，不是结论错误。格式问题，记录在案，不返工。

---

## 2. 裁定（逐条）

| # | 事项 | 裁定 | 动作 |
|---|---|---|---|
| **D1** | git status 含 M0 未跟踪产物 | **不属 B0**。三个 `app/scripts/*.py` 与 `data/` 是我 M0 的产物，B0 之前就存在 | 记为 A-1：M0 单独提交；`data/` 进 `.gitignore`。不阻塞 B0 |
| **D2** | T10 命令 3 范围过宽 | **接受，是我的命令写错了**。它必然命中提案与 roadmap | 命令收窄，见 §4 |
| **D4** | query-api 旧验收项与 L2 冲突 | **接受，必须改**。是我 design 漏了 | 新增 T11 |
| **D5** | 评测基线失效 | **接受，DoD 7 作废**。dw 已被 M0 换成链式模型，v1/v2 用例引用 `dim_region` 必失败 | 改 DoD 7；登记技术债，见 §6 |
| **D6** | 编号体系 | **你的实现对，我的设计错**。`archive/lingxi-agent` 已用 L6=流式进度、L7=LLM 容错；我再拿 L6 表示"工作流可预测"，等于一号两义 | 不复用 L 编号，改 P1/P2，见 §3 |
| **D7** | 「辖域回显」proposal 有、design 无 | **我的 proposal 写多了**。该字段属 M1 的 SSE L1，不进 B0 | 我删 proposal 措辞；B0 不做 |
| **D8** | metric-governance 无分级标注 | **接受**。"原样取"是防改写语义，不是禁止加格式标注 | 新增 T14 |

---

## 3. 编号最终裁定（覆盖 `09` §4 与 `design` §3.2）

**原则：编号一旦发布就不复用。** `L1–L7` 在 v1 已有含义，v2 不得重定义。

| 编号 | 含义 | 来源 |
|---|---|---|
| **A1** | SQL 只允许 SELECT | v1 保留 |
| **A2** | 校验先于执行 | v1 保留（由清单升为铁律） |
| **A3** | dw 只读账号（root 仅离线造数） | v1 保留 + 例外条款 |
| **P1** | 辖域强制 | **v2 新增**（原方案里的 L4） |
| **P2** | 口径唯一 | **v2 新增**（原方案里的 L5） |
| **E2** | SSE 分级（L0 四字段 / L1 登记） | v1 改写 |
| **E4** | 会话归属 + 5 轮 | v1 升级 |
| **K1** | 知识库幂等 | v1 保留 |

工作流约束**保留编号「约束 D」**，只替换内容（manifest 契约），不参与八条计数。
`E1 / E3` 属工程约束，单列，不计入八条。

> 这样做的代价：`09` 与 `design` 里的 L1–L7 表述作废，需更新；收益：历史 16 个 change 的引用不失联。

---

## 4. 修订后的 T10 命令（范围收窄）

```powershell
cd E:\学习\智数

# ① 只应出现文档改动（M0 未跟踪产物除外，见 D1）
git status --short

# ② 八条铁律
(Select-String -Path openspec\project.md -Pattern '^\- \*\*(A|P|E|K)\d').Count    # = 8

# ③ 残留表述：只扫基线文件，不扫提案/路线图
$baseline = @('openspec\project.md','openspec\config.yaml','AGENTS.md') +
            (Get-ChildItem openspec\specs -Filter *.md).FullName
$baseline | Select-String -Pattern '13 节点固定|不可增删|约束 L[4-7]'            # 0 命中

# ④ B0 前后一致性（不跑评测，见 D5）
git diff --stat -- data-lx-agent/eval data-lx-agent/app
```

**DoD 7 改为**：`git diff` 显示 `app/` 与 `eval/` 零改动。
不再要求"评测与之前一致"——评测在 M0 换模型后已失效，属技术债（§6）。

---

## 5. 补充任务卡（可直接转交）

### T11 · 修 query-api 旧验收项（D4）

- 改哪里：`openspec/specs/query-api.md` 末尾验收标准
- 怎么改：把「CORS 允许跨域，file:// 页面可访问」替换为
  「本地调试允许跨域；生产必须白名单（见跨域节 [L2]）」
- 别动：其它验收项
- 验收：`Select-String -Path openspec\specs\query-api.md -Pattern 'CORS 允许跨域'` → 0
- 证据：命令 + 输出 + 替换前后两行

### T12 · project.md 编号改名（D6）

- 改哪里：`openspec/project.md`
- 怎么改：
  1. `- **L4（辖域强制）**` → `- **P1（辖域强制）**`
  2. `- **L5（口径唯一）**` → `- **P2（口径唯一）**`
  3. `### 约束 L6 · 工作流可预测` → `### 约束 D · 工作流可预测`
  4. 第 54 行索引注里的 `约束 L6` 同步改为 `约束 D`
  5. 八条铁律索引表按 `A1/A2/A3/P1/P2/E2/E4/K1` 重排
- 别动：铁律正文措辞；`约束 D` 的 manifest 内容
- 验收：
  ```powershell
  Select-String -Path openspec\project.md -Pattern '约束 L[4-7]|TBD'    # 0
  (Select-String -Path openspec\project.md -Pattern '^\- \*\*(A|P|E|K)\d').Count  # 8
  Select-String -Path openspec\project.md -Pattern 'P1|P2'               # ≥4
  ```
- 证据：三条命令 + 输出

### T13 · AGENTS.md 与 config.yaml 同步编号（D6）

- 改哪里：`AGENTS.md` 八条铁律列表；`openspec/config.yaml` context 段
- 怎么改：`L4` → `P1`，`L5` → `P2`；工作流一条写「以 `add_node`/`graph-manifest.yaml` 为准（约束 D）」
- 别动：其余条目
- 验收：
  ```powershell
  Select-String -Path AGENTS.md,openspec\config.yaml -Pattern 'L4|L5'   # 0
  Select-String -Path AGENTS.md -Pattern 'P1|P2'                        # ≥2
  ```
- 证据：命令 + 输出

### T14 · metric-governance 补分级标注（D8）

- 改哪里：`openspec/specs/metric-governance.md`（以及变更内同名文件，保持一致）
- 怎么改：只加标注，不改文字——
  - §1 唯一来源 → `[L0]`
  - §2 条目结构 → `[L1]`
  - §3 24 指标范围 → `[L1]`
  - §4 变更流程 → `[L0]`
  - §5 证明方式 → `[L0]`
- 别动：任何正文措辞、数字（20/4）
- 验收：
  ```powershell
  Select-String -Path openspec\specs\metric-governance.md -Pattern '\[L0\]|\[L1\]' | Measure-Object
  # ≥ 5
  (Get-Content openspec\specs\metric-governance.md).Count   # 与改前相差 ≤ 5 行
  ```
- 证据：命令 + 输出 + `git diff --stat`

---

## 6. 技术债登记（必须让项目 Owner 知道）

| # | 债 | 影响 | 偿还 |
|---|---|---|---|
| **TD-1** | v1（26 条）+ v2（20 条）评测用例全部失效：`dim_region`/`dim_customer` 已被 M0 删除 | **当前任何变更都没有评测护栏**；简历里的 100% / 80.0% 是 v1 数据模型下的历史值 | eval-chain（M6），在链式模型上重建 |
| **TD-2** | M0 三个脚本与 `data/` 未提交 | 无法回滚、无法追溯 | M0 补一次提交 + `data/` 进 `.gitignore` |
| **TD-3** | 约束 D 的 manifest 文件尚未创建 | 过渡期内"节点集合不得变动"靠人自觉 | B1 |

> TD-1 优先级最高：**没有护栏的重构，全靠人眼**。建议 B0 归档后立刻做 eval-chain 的最小版本（先 10 条，覆盖区域/周/门店），再继续 M1。

---

## 7. 结论与下一步

| 项 | 状态 |
|---|---|
| T1–T9 | ✅ 通过（T4 仅格式问题） |
| T11–T14 | ⏳ 转交 WorkBuddy |
| B0 归档 | ⏳ 待 T11–T14 完成 + 我复检 |
| 下一变更 | B3（`metric_info` 加字段），但建议**先做 eval-chain 最小版**补护栏 |

**给 WorkBuddy 的一句话**：D1/D5 不追责，D2/D4/D6/D7/D8 已裁定，按 T11–T14 补齐即可，别扩大范围。
