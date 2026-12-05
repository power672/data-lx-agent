# Spec: H3 基线一致性与交接

## 需求 1 · 基线事实一致

- `openspec/project.md` 技术栈表不得出现 TEI / 8081
- `openspec/project.md` 约束 D 的节点数必须为 12，且列出的节点名与 `app/agent/graph.py` 的 `add_node` 一一对应
- `openspec/config.yaml` 的 `context` 与技术栈表同步（不得出现 TEI，节点数 12）
- `foundation-layer/specs/t2-docker-infra.md` 只描述 4 个服务（mysql / qdrant / elasticsearch / kibana），不含 TEI 与 8081
- `foundation-layer/specs/t3-config.md` 的 embedding 示例为 `model` + `model_path`，不含 host/port

## 需求 2 · 交接文件 `AGENTS.md`

**Given** 一个没有本项目上下文的 AI 首次进入项目
**When** 只读根目录 `AGENTS.md`
**Then** 能复述：必读顺序、5 条铁律、至少 3 条禁止事项、至少 2 条验证命令

文件必须包含以下小节：
1. 项目一句话
2. 开始前必读（顺序）
3. 五条铁律
4. 工作流（propose → review → apply → verify → archive）
5. 禁止清单
6. 验证命令
7. 目录速查
8. 当前状态

## 需求 3 · 变更目录卫生

- `openspec/changes/` 下只允许存在未完成变更
- 已归档变更必须包含：`proposal.md`、`design.md`（可选）、`specs/`、`tasks.md`、`verification.md`
- 归档不得修改原 `tasks.md` 的勾选状态（证据另存 `verification.md`）

## 验收标准

- [ ] 扫描 openspec（排除 changes/harden-closeout/）搜 '\bTEI\b|8081|13 节点' 无命中
- [ ] 根 AGENTS.md 八个章节齐全
- [ ] 四个已完成变更已移入 archive/ 且各有 verification.md
