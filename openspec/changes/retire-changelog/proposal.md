# Proposal

## Why

`changelog.md` 与探针④ 建于 `openspec archive` 无法自动合并 delta 的时期，
用于手工记录「哪个变更合并了什么」。
现在 archive 已可自动合并（2026-12-11 实测 `+4 added / ~0 / -0`），
而 `archive/<日期>-<变更名>/specs/<cap>/spec.md` 本身就是当时的 delta 原文，
记录能力比手写一行更强。
保留它意味着每次归档要手工写一行、靠探针④ 强制；而探针④ 本就检测不了
「delta 缺失后手工并入」这种情形（已在它的输出中标注该边界）。
一条目的已被工具替代的规则继续存在，只会增加负担。

## What Changes

1. 删除 6 份 `changelog.md`（eval-contract / metric-governance / org-scope-auth /
retrieval-contract / semantic-slots / sql-security）
2. 删除探针④（合并留痕），其余探针序号前移，输出改为 `[1/6]`–`[6/6]`
3. 更新引用该机制的文档：`07` 的探针清单与归档规则、`AGENTS.md` 的探针条数、
`14-文档同步对照` 若有提及
4. `12-OpenSpec对齐评估` 不删除历史记录，但标注「changelog 机制已于 2026-12-11 退役」

## What Does Not Change

- 不改任何基线正文（`spec.md`）
- 不改归档目录内容
- 不削弱可追溯性：`archive/` 与 `git log` 仍是权威记录

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 6 份 changelog 已删除 | 目录下无 changelog.md |
| 2 | 探针序号 | `[1/6]`–`[6/6]` 连续，无跳号 |
| 3 | 探针⑥（文档数字）的探针条数检查 | 期望值改为 6，仍通过 |
| 4 | 全库 grep | 无「七条探针」「④ 合并留痕」残留（archive 除外） |
| 5 | `openspec validate --specs` | 9 passed |
| 6 | `openspec validate retire-changelog` | 通过 |

## Risks

| 风险 | 对冲 |
|---|---|
| 丢失人类可读的合并摘要 | `archive/` 目录含 delta 原文；`git log -- <cap>/spec.md` 可追 |
| 探针减少被误读为守护变弱 | proposal 写明减少的是一条冗余检查；`roadmap/12` 记录退役理由 |
| 别处仍引用 changelog | 验收第 4 条用 grep 兜底 |