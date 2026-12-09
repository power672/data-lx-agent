# 验收结论：baseline-v2（B0）

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-09 |
| 验收人 | lead（设计/评审） |
| 实现范围 | T1–T15：改造 5 份基线（project.md / sse-protocol / query-api / sql-security / conversation-storage）＋新增 2 份（org-scope-auth / metric-governance）＋同步 AGENTS.md、config.yaml |
| 证据来源 | `progress.md` 各卡输出；review-r1 / review-r2；本次全量复核 |
| 代码影响 | `app/` `eval/` `frontend/` **零改动**（`git diff --stat` 为空） |

---

## 1. 全量复核（带阳性对照）

| 检查 | 期望 | 实测 | 判定 |
|---|---|---|---|
| 阳性对照（归档文件搜 `约束 L[4-7]`） | > 0 | **4** | ✅ 证明正则可命中，下方 0 非假阴性 |
| 基线范围 `约束 L[4-7]\|新增 L 段\|不可增删\|13 节点固定` | 0 | **0** | ✅ |
| 八条铁律条目 | 8 | **8** | ✅ |
| 铁律顺序 | A1 A2 A3 P1 P2 E2 E4 K1 | **完全一致，无重复** | ✅ |
| 约束 D | ≥1 | **2**（索引注 + 标题） | ✅ |
| AGENTS/config 内 `L4\|L5` | 0 | **0** | ✅ |
| 两份新 spec 与变更内副本 | 哈希一致 | **True / True** | ✅ |
| `app/ eval/ frontend/` 改动 | 空 | **EMPTY** | ✅ |

---

## 2. DoD 逐条

| # | 条件 | 结果 |
|---|---|---|
| 1 | T1–T15 完成且验收通过 | ✅ |
| 2 | git status 只含 `openspec/**` 与 `AGENTS.md` | ✅（另 4 项为 M0 未跟踪产物，属 D1，不计入 B0） |
| 3 | 基线零残留（含阳性对照） | ✅ |
| 4 | 八条铁律两文件一致 | ✅ |
| 5 | 两份新 spec 已进 `openspec/specs/` | ✅ |
| 6 | 证据包齐全 | ✅ |
| 7 | `app/ eval/` 零改动（替代原"评测一致"） | ✅ |

---

## 3. 本变更产生的基线

| 变更类型 | 文件 | 生效 |
|---|---|---|
| 改造 | `project.md`（边界 v2 / 八条铁律 / 约束 D 内容替换） | v2 生效 |
| 改造 | `specs/sse-protocol.md`（L0/L1/L2 + 登记表 + 忽略未知字段） | v2 生效 |
| 改造 | `specs/query-api.md`（Authorization 待实现 / scope / 跨域降为 L2） | 契约生效，实现待 M1 |
| 改造 | `specs/sql-security.md`（第四道防线：辖域注入） | 契约生效，实现待 M1 |
| 改造 | `specs/conversation-storage.md`（owner_id / 归属校验待实现） | 契约生效，实现待 M1 |
| 新增 | `specs/org-scope-auth.md` | 生效 |
| 新增 | `specs/metric-governance.md` | 生效 |
| 同步 | `AGENTS.md`、`config.yaml` | 生效 |

**过渡期**：鉴权、辖域注入、归属校验、graph-manifest 均标注"待实现"，实现前不得声称已完成。
**历史引用**：`archive/` 下 16 个 change 的 L4/L6/L7 等编号保持原义，不改写；v2 编号与之一一对照。

---

## 4. 遗留与债务（不阻塞归档，但需排期）

| # | 债 | 影响 | 承接 |
|---|---|---|---|
| TD-1 | v1（26）+ v2（20）评测用例全部失效（dw 已换链式模型） | **当前无评测护栏** | `eval-chain`（建议先做最小版 10 条） |
| TD-2 | M0 的三个脚本与 `data/` 未提交 | 无法回滚/追溯 | M0 补提交；`data/` 进 `.gitignore` |
| TD-3 | `graph-manifest.yaml` 未创建 | 过渡期"节点集合不得变动"靠自觉 | B1 |

---

## 5. 归档

- 归档动作：`openspec/changes/baseline-v2/` → `openspec/changes/archive/baseline-v2/`
- 归档后保留：proposal / design / specs / tasks / progress / **review-r1 / review-r2** / verification
- 归档后基线：`openspec/project.md` v2 与 `openspec/specs/*` 生效，后续变更按 v2 引用
- 提交建议（两次 commit，便于回溯）：
  1. `chore(m0): 连锁数据模型与造数脚本`（含 `.gitignore` 补 `data/`）
  2. `docs(spec): 基线 v2（B0）`（本变更全部文档）

**结论：B0 通过验收，可归档。**
