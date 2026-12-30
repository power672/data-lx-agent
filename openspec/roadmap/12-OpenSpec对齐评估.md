# 12 · OpenSpec 对齐评估与结论

> 评估日期 2026-12-10。记录一次「向官方规范对齐」的过程、实测证据与最终决策。（历史快照：2026-12-10 · 当前状态看 11，路线看 03）
> 本文是决策留痕：做了什么、没做什么、为什么不做，均附复现方式。

## 1. 起因

`openspec validate` 报 `No deltas found`。排查发现：项目全部变更的 delta 格式与官方解析器不兼容
——`## ADDED Requirement`（单数）、`### Scenario`（3 级）、`specs/<name>.md`（平铺）。
复数形式 `## ADDED Requirements` 在全部归档中出现 **0 次**。

## 2. 做了什么

| # | 动作 | 结果 |
|---|---|---|
| 1 | 8 份基线 `specs/<name>.md` → `specs/<name>/spec.md` | 纯 rename，`git diff --diff-filter=M` 为空 |
| 2 | 补建第 9 份基线 `semantic-slots`（原 delta 未并入） | 修复 1 次真实漏合并 |
| 3 | 更新 3 处路径引用 | `specs/[a-z-]+\.md` 命中 0 |
| 4 | `baseline-consistency` 的 delta 改标准格式（拆两个能力） | `validate` → valid，exit 0 |
| 5 | Scenario 关键词改 `- **GIVEN**` / `- **THEN**` | warning 11 → 3（余 3 条为中文不适用 RFC2119） |
| 6 | 给 5 份被 delta 改过的基线建 `changelog.md` 并回填历史 | 补上"合并留痕" |
| 7 | 两次实验验证 `openspec archive` 的真实门槛 | 均 Aborted，见 §5 |

## 3. CLI 工具清单（v2.2.0）

| 命令 | 作用 | 是否使用 |
|---|---|---|
| `init` / `update` / `install` | 初始化 / 刷新指令 / 装独立版 | 否 |
| `list` | 列变更、`--specs` 列基线 | 是 |
| `view` | 交互式面板 | 否（无自动化价值） |
| `change show\|list\|validate` | 变更查看与校验 | 是（validate） |
| `archive` | 归档并**尝试自动合并 delta** | 是（试两次均失败） |
| `spec show\|list\|validate` | 基线查看与校验 | 是（`validate --specs`） |
| `validate` | 校验，支持 `--all/--changes/--specs/--archived/--strict/--json` | 是 |
| `validate --archived` | 校验归档变更 tasks 是否全完成 | **否**（可考虑接入 pre-commit） |
| `schema`（实验性） | 自定义工作流 schema（fork/init/validate） | 否（仅查询） |

## 4. 官方格式要求（实测）

- **delta**：`changes/<id>/specs/<capability>/spec.md`；`## ADDED Requirements`（复数）；
`### Requirement:`；`#### Scenario:`（4 级）且须含 `- **WHEN**` / `- **THEN**`
- **基线**：须含 `## Purpose` 与 `## Requirements`；**每个 Requirement 至少 1 个 Scenario**（硬性）
- **proposal**：须含 `## Why` 与 `## What Changes`（本项目未用，仅 warning）

## 5. 未实现项与原因（证据）

| # | 未实现 | 原因 | 证据 |
|---|---|---|---|
| 1 | 9 份基线改需求骨架 | 每个 Requirement 必须挂 Scenario；基线内容是表格/阈值/公式（13 条用例表、24 指标口径表），改写需为约 35 个章节各编场景，2–3 小时且语义变形 | 实验二：加骨架后仍报 `Requirement must have at least one scenario`，archive Aborted |
| 2 | `archive` 自动合并 | 依赖第 1 项；且 archive 会**重建** spec 文件而非追加 | 两次实验均 `Aborted. No files were changed.` |
| 3 | proposal 加 Why/What Changes | 仅 warning，不阻断 | validate 标记为非阻断 |
| 4 | 接入 `validate --archived` | 未评估收益 | 未试 |

## 6. 决策

1. 对齐到此为止：完成目录结构与 delta 格式（约 60%），放弃基线体裁改造（剩余 40%）。
2. 定位：OpenSpec 作为**格式校验器 + 目录约定**使用，不使用其 archive 自动合并。
3. 替代：基线维护 `changelog.md` 记录合并留痕，由 `check_contracts.py` 探针校验。
4. 不追求 100% 合规：本项目基线是契约手册，与「需求清单」体裁不同，
强改的收益小于内容损坏风险。

## 7. 复现

```powershell
cd E:\学习\智数
openspec --version                              # 2.2.0
openspec list --specs                           # 9 项，requirements 0
openspec validate --specs                       # 每份报缺 Purpose/Requirements
openspec validate baseline-consistency          # valid, exit 0
git diff --diff-filter=M --stat openspec/specs  # 空
```

## 8. 修正（2026-12-10）：对齐已完成

§5 与 §6 的「放弃对齐」结论已被推翻。原因是当时的实验**没有试到最接近可行的路径**：

| 实验 | 做了什么 | 结果 |
|---|---|---|
| 一 | 基线加 Purpose/Requirements 骨架 | ✗ Requirement 无 Scenario |
| 二 | 单需求包装（1 个 Requirement + 1 个 Scenario） | ✗ Requirement 正文无 SHALL |
| 三 | 每条 Requirement 补含 SHALL 的正文 | ✓ archive 成功（2026-12-10） |

**关键发现**：`### Requirement:` 的正文必须含 `SHALL` 或 `MUST` 且非空，
否则是 ERROR（不是 WARNING）。补上这一句后，表格可原样保留在需求正文下，
整份基线即可通过校验并被 archive 正确合并。

结果：9 份基线全部改写完成，`validate --specs` 9 passed，
`archive` 端到端合并成功（`+1 added / ~0 / -0`，表格零丢失）。

**定位修正**：OpenSpec 从「格式校验器」升级为「完整工作流」——
归档改用 `openspec archive`，手工合并取消；changelog 与探针④ 保留作兜底。

**教训**：说不行为之前，要确认已试过最接近可行的那条路。
前两次实验都停在「差一步」的位置，就下了结论。

### 遗留 warning（明确接受）

`openspec validate --specs` 常驻 2 条 WARNING（**当时**）：

- `eval-contract` requirements[0]（用例集）：13 行用例表计入需求正文，>500 字符
- `sse-protocol` requirements[1]（核心字段）：四字段表同理

原因：本项目基线是"契约手册"体裁，表格即契约内容；工具的 >500 字符建议面向
"短句 + 场景"的写法。

决定：**接受，不拆分、不挪附录。** 拆会削弱可读性与血缘，收益仅为消除 warning。

若将来需要零 warning，可按"每条需求拆 3–4 行表"处理，届时单独评估。

### 该补充机制已于 2026-12-11 退役

本文 §2 第 6 项、§6 决策第 3 条提到的「changelog + 探针④」机制，
在 archive 可自动合并后已成为冗余：归档目录本身即 delta 原文记录。
已于 `retire-changelog` 变更中删除 6 份 changelog 与探针④，
探针由 7 条减为 6 条。历史记录保留不变。
