# Proposal

## Why

详见 `openspec/roadmap/16-流式终止与超时设计.md` §一。要点：服务层有**三条静默终止路径**——
流正常关闭（HTTP 200）、无 result、无 error、无 clarify，客户端只看到「进度停住然后没了」。
三条分别是：心跳杀任务（`asyncio.wait_for` 超时会 cancel 被等待的协程）、
指标全剔不写 clarify（`filter_metric.py:82-84` 的短路让反问分支成为死代码）、
校验重试耗尽（`retry_count >= 3` 直接 END，`validate_sql` 只写 `state["error"]` 不推帧）。

**路径 2 已于实施当日撤回**：明细类问句本就不需要指标，LLM 剔空是正常结果；
当初判定它有问题的依据来自一次编码错误的请求（判据 16，中文被发成 `?`）。
本变更只修路径 1 与路径 3。

伴生问题：审计把「什么都没产出」记成 `outcome: "ok"`（监控面板永远全绿）。

## What Changes

- `query_service.py`：心跳从 `asyncio.wait_for(anext())` 改为 `asyncio.wait` 循环，
  心跳只保活、不取消工作；新增整次查询总超时 `_TOTAL_TIMEOUT = 180`，超时推 error 帧
- `query_service.py`：收尾补帧从「只认 fatal_error / clarify」扩到「也认 `state["error"]`」，
  兜住重试耗尽这条确定性静默路径
- ~~`filter_metric.py`：把「无身份」与「LLM 剔空」拆成两个分支，后者写 clarify~~
  **已回退（2026-12-18）**：明细类问句本就不需要指标，LLM 剔空是正常结果；
  在此反问会把 C31 这类明细查询拦下（实测评测 36/36 → 34/36）。
  `filter_metric` 恢复原状，仅加 6 行注释说明为何不能改。
- `query_service.py`：审计 outcome 改为有限枚举
  （`rejected / timeout / error / clarify / ok / empty`），`empty` 出现即打 warning
- 新增 `tests/test_silent_termination.py`（3 条，覆盖路径 1 与路径 3）

> **不含** ranking 判据的列定位修复——那是独立缺陷，见 `fix-ranking-judge`。

## What Does Not Change

- 不改 `graph.py` 的路由与节点数（仍 17 节点）——本变更只改服务层
- 不改 `filter_metric.py` 的行为（见上，已回退；只留注释）
- 不改任何基线 / delta（`skip_specs: true`：本次是行为修复，无新需求要写进基线。
  「终止帧不变式」的契约化是二期，见 `roadmap/16` §三，留给下一个变更）
- 不改前端；不改评测集
- 既有测试一条不改（见 tasks 4.1 的判定）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 注入 35 秒慢节点 | 仍拿到 result 帧（旧实现会静默终止） |
| 2 | 总超时 | 收到 error 帧，文案含「超时」 |
| 3 | 重试耗尽 | 收到 error 帧（旧实现无帧） |
| 4 | 明细类问句（C31） | 不被 clarify 拦下，正常出 SQL |
| 5 | pytest 全量 | 172 passed（169 + 3） |
| 6 | 探针七条 | 全 PASS |

## Risks

| 风险 | 对冲 |
|---|---|
| ~~`filter_metric` 改动误伤明细类问句~~ | **已发生并回退**：C31 实测失败（被 clarify 拦下），评测 34/36。教训见 `roadmap/16` §一「路径 2 撤回」与判据 16。同批失败的 C33 是另一回事（`ranking` 判据看错列），见 `fix-ranking-judge` |
| 总超时 180 秒对评测（`run_eval.py` 直接调 `graph.astream`）不生效 | 本变更只覆盖服务层；评测走不到这条路是已知缺口，三期修（`roadmap/16` §三） |
| `asyncio.wait` 循环里 `task.result()` 可能抛 `StopAsyncIteration` | 已用 `except StopAsyncIteration: break` 包住；`finally` 里 cancel 未完成的任务，避免生成器悬空 |
| 审计枚举改了，历史日志里的 `ok` 与新 `ok` 语义不同 | 新 `ok` 定义更严（必须有 result），旧数据不会误读成「有产出」的情况极少；如实记录在 tasks 5.2 |
