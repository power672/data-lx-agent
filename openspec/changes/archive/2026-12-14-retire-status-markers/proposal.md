# Proposal

## Why

基线的 7 处写着手工状态标记，其中 3 处已经是错的：`org-scope-auth` 前言写
「待实现（M1）」而行级/列级/指标级早已落地；`query-api` 与 `sql-security`
的表格里写「[status: 待实现（M1）]」而辖域校验 M1b-1 已完成。

根因是「状态」被写进了不该写的地方。OpenSpec 的 specs 描述当前契约，
本不含"实现进度"；加进去就得靠人记得更新，忘了就撒谎。

7 处里，4 处可由 delta 修正（2 个 Requirement 标题走 RENAMED，
2 个 Requirement 内表格走 MODIFIED）；3 处是文件前言，delta 没有对应操作段，
只能手改——本变更记录这次例外。

## What Changes

- delta 修正 4 处：`conversation-storage` 与 `retrieval-contract` 的
  Requirement 标题（RENAMED）；`query-api` 与 `sql-security` 的表格单元格（MODIFIED）
- 手改 3 处文件前言：`org-scope-auth`、`metric-governance`、`semantic-slots`
- 状态统一由 `roadmap/11` 的分层状态表承载

## What Does Not Change

- 不改任何 Requirement 的语义、正文与 Scenario 名
- 不改探针③ 的映射键（按 cap#标题片段匹配，去掉 status 后仍命中）
- 不新增或删除需求

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `grep 'status:' openspec/specs/*/spec.md` | 0 处 |
| 2 | `openspec validate --specs` | 9 passed |
| 3 | 探针六条 + 自检 | 全 PASS |
| 4 | 探针③ 的 10 条映射仍全部命中 | 是 |

## Risks

| 风险 | 对冲 |
|---|---|
| 改标题导致探针③ 键失效 | 键为片段匹配，去掉 status 后片段仍在 |
| MODIFIED 丢掉 Scenario 名 | 整块复制基线，只删 status 文本，不动其余 |
| 手改前言破坏契约 | 只删状态句，不动任何 Requirement |
