# 官方模板（OpenSpec v2.2.0）

来源：`node_modules/@fission-ai/openspec/schemas/spec-driven/templates/`
用途：写变更时对照格式，避免手搓偏离。

| 文件 | 用在哪 |
|---|---|
| `proposal.md` | 变更的提案（`## Why` / `## What Changes` / `## Capabilities`） |
| `spec.md` | 基线（`## Purpose` / `## Requirements` / `### Requirement:` / `#### Scenario:`） |
| `tasks.md` | 任务单（`- [ ]` 复选框，工具据此判断完成度） |
| `design.md` | 设计文档 |

**注意**：`openspec init` 不会生成这些模板，且会覆盖 `openspec/config.yaml`
（冲掉其中的 `context` 段）。**不要对已有项目跑 init。**
