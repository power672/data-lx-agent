# Proposal

## Why

2026-12-15 把 AGENTS.md 的验证命令逐条照抄实跑，发现两类问题：

**一、冒烟命令照抄跑不通。** 文档写
`uv run --env-file .env python scripts/smoke_query.py`，
而脚本签名是 `smoke_query.py <query> <thread_id> [--token]`，
且 `/api/query` 自 M1b-1 起要求身份。实跑 exit 2，报「缺少 query, thread_id」。

**二、`claim --all-null-to u-admin` 仍要求 `--user`。**
该参数在批量模式下多余（`--all-null-to` 的值已是目标用户），
实跑报 `error: the following arguments are required: --user`。

两者都是「文档/接口与实际不符」，而它们都能被「照文档跑一遍」发现——
这正是本变更的验证方式。

## What Changes

- AGENTS.md 的冒烟命令改为两行：先签 token，再带 `<query> <thread_id> --token`
- 逐个核对其余验证命令与脚本签名，不符的一并修正
- `claim_conversations.py` 的 `--user` 改为 `--thread` 模式必填；
批量模式下若给出且与 `--all-null-to` 不一致则报错

## What Does Not Change

- 不改任何业务逻辑
- 不改 claim 的实际写入行为（只改参数校验）
- 不改基线与 delta

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | AGENTS.md 的冒烟命令照抄执行 | 成功返回 result |
| 2 | `claim --all-null-to u-admin --as u-ops --dry-run` | 不再报错 |
| 3 | `claim --thread t-x --as u-ops`（无 --user） | 明确报错「--thread 模式必须给 --user」 |
| 4 | `claim --all-null-to u-admin --user u-other --as u-ops` | 报「不一致」 |
| 5 | pytest | 无回归（当前 102；本变更新增 3 条 → 105） |
| 6 | 探针七条 + 自检 | 全 PASS |

> `--user` = 归属人（真实 persona）；`--as` = 执行者（运维账号 u-ops）。
> 两者语义不同，验收命令里不写成同一个值。

## Risks

| 风险 | 对冲 |
|---|---|
| 去掉 --user 必填后，误把批量当成单条 | 两个模式互斥参数保留；无 --thread 也无 --all-null-to 时报错 |
| 改参数影响既有脚本调用 | grep 全仓确认无其它调用点 |
