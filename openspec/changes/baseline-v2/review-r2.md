# 评审记录 R2：T11–T14 复核

> 评审人：lead　时间：2026-12-09
> 结论：**T11–T14 通过**。WorkBuddy 报的 5 处发现全部成立，其中 **R1-4 是我给的验收命令缺陷（假通过）**。
> B0 归档只差 T15（4 处编号残留）。

---

## 1. 我的独立复检（带阳性对照）

| 检查 | 命令要点 | 实测 | 判定 |
|---|---|---|---|
| 阳性对照 | 对 `archive/lingxi-agent/.../t13-recall-layer.md` 搜 `约束 L[4-7]` | **4** | ✅ 证明正则有效，下面的 0 不是假通过 |
| T11 旧验收项 | `query-api.md` 搜 `CORS 允许跨域` | **0** | ✅ |
| T12 编号 | `project.md` 搜 `**P1/**P2` | **4** | ✅ |
| T12 残留 | `project.md` 搜 `约束 L[4-7]` | **0** | ✅ |
| T13 | `AGENTS.md` + `config.yaml` 搜 `L4|L5` | **0** | ✅ |
| T14 | `metric-governance.md` 搜 `[L0]|[L1]` | **5** | ✅ |
| **新发现** | `specs/*.md` 搜 `约束 L[4-7]` | **2** | ❌ 见 R1-1 |
| **新发现** | `project.md` 搜 `新增 L 段|约束 L ·` | **2** | ❌ 见 R1-2/R1-3 |

---

## 2. 五处发现的裁定

| # | 发现 | 裁定 | 处理 |
|---|---|---|---|
| **R1-1** | 两份新 spec 第 3 行仍写「约束 L4/L5」，改名后成悬空引用 | **成立，必须修** | T15 |
| **R1-2** | `project.md:55`「新增 L 段」已失效（现为 P 段） | **成立** | T15 |
| **R1-3** | `project.md:64` 标题「约束 L · 辖域、口径与幂等」，子项已是 P1/P2 | **成立** | T15 |
| **R1-4** | `$baseline \| Select-String` 检索的是路径字符串，恒返回 0 | **成立，是我的错**。这是假通过，比漏检更危险 | 见 §3 |
| **R1-5** | PS 5.1 `Get-Content` 对 LF-only 文件计数失真（110 行显示 94） | **成立，记录口径** | 行数一律用 `wc -l` 或 `ReadAllLines` |

**关于 R1-4**：我上一轮给的 `$baseline | Select-String -Pattern ...` 语法上确实不检索内容，任何实现都会"通过"。
WorkBuddy 没有顺水推舟报 0 命中，而是自己发现并停下——**这是本轮最值得肯定的一次判断**。

---

## 3. 流程修正：阴性断言必须配阳性对照

写入 `roadmap/07-设计与评审机制.md` 第 6 节：

> **验收命令三件套**：
> 1. **阳性对照**：先对一个"确实包含目标"的已知文件跑同一正则，期望 > 0
> 2. **阴性断言**：再对目标范围跑，期望 = 0
> 3. **范围显式**：用 `-Path $files`，不用管道传路径；范围写死，不用"全目录排除"
>
> 只有 1 通过、2 也为 0，才能判"零残留"。**没有阳性对照的 0 命中，一律视为未验证。**

---

## 4. 补充任务卡 T15（可直接转交）

### T15 · 清理编号残留（4 处）

| # | 文件 | 改前 | 改后 |
|---|---|---|---|
| 1 | `openspec/specs/org-scope-auth.md:3` | 落地 `project.md` 约束 **L4**（辖域强制） | 约束 **P1**（辖域强制） |
| 2 | `openspec/specs/metric-governance.md:3` | 落地 `project.md` 约束 **L5**（口径唯一） | 约束 **P2**（口径唯一） |
| 3 | `openspec/project.md:55` | 编号沿用 v1 的 A/E/K 体系并新增 **L 段** | 新增 **P 段**（P1/P2） |
| 4 | `openspec/project.md:64` | `### 约束 L · 辖域、口径与幂等（v2 新增）` | `### 约束 P · 辖域、口径与幂等（v2 新增）` |

- 变更内 `changes/baseline-v2/specs/` 的两份同名文件**同步**，保持逐字节一致
- 别动：正文措辞、八条铁律列表、约束 D
- 验收：
  ```powershell
  # ① 阳性对照（历史归档确实含 L6/L7）
  (Select-String -Path openspec\changes\archive\lingxi-agent\specs\t13-recall-layer.md -Pattern '约束 L[4-7]' | Measure-Object).Count   # ≥1

  # ② 阴性断言（写死范围，不用管道）
  $files = @('openspec\project.md') + (Get-ChildItem openspec\specs -Filter *.md).FullName
  (Select-String -Path $files -Pattern '约束 L[4-7]|新增 L 段' | Measure-Object).Count   # = 0

  # ③ 两份新 spec 与变更内副本一致
  foreach($f in 'org-scope-auth.md','metric-governance.md'){
    (Get-FileHash "openspec\specs\$f").Hash -eq (Get-FileHash "openspec\changes\baseline-v2\specs\$f").Hash
  }   # True / True
  ```
- 证据：三条命令 + 原始输出

---

## 5. B0 归档条件

| # | 条件 | 现状 |
|---|---|---|
| 1 | T1–T14 通过 | ✅ |
| 2 | T15 通过 | ⏳ |
| 3 | 基线文件零残留（含阳性对照） | ⏳ |
| 4 | `app/` `eval/` `frontend/` 零改动 | ✅ |
| 5 | `progress.md` 记录完整 | ✅ |

T15 通过后 B0 即可 archive；archive 前请把 `review-r1.md`、`review-r2.md` 一并保留在变更目录。

---

## 6. 技术债（不变，仍需先处理）

**TD-1：v1/v2 评测用例全部失效，当前无评测护栏。**
B0 归档后，建议先做 `eval-chain` 最小版（10 条），再进 B3 / M0-5。
否则后续每次改动都只能靠人眼，回归风险由"可见"变"不可见"。
