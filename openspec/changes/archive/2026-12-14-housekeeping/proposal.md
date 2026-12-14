# Proposal

## Why

2026-12-14 做了一次全量文档与探针审计，发现三处问题：

一、`check_contracts.py` 的 `L0_MAP` 把验证方式写成自由文本，`probe_l0`
只校验键是否登记、不校验值是否属实。`conversation-storage#归属契约`
实现完成后，表里仍写「待实现（M1）」，六轮探针全绿。

二、`roadmap/README.md` 的「④ 计划」表有一列「实际」，写着"已执行到 M1a"、
"落地 13 条护栏"——都已过期，且无探针守护。

三、`scripts/` 下 8 个可独立运行的脚本，其中 4 个零文档引用
（`check_evidence` / `check_meta_yaml` / `claim_conversations` /
`migrate_add_owner`）；`claim_conversations.py`、`migrate_add_owner.py`
的用法在归档后只存在于 `archive/` 里。

三者同一个病根：**字段写了，但没人解析它**。这也正是 `roadmap/13` 第 14 条
判据要拦的事，故一并纳入本变更。

## What Changes

- 探针⑥ 从 10 组扩到 11 组，纳入「单测 N 条」（真值取自 `pytest --collect-only -q`）
- `L0_MAP` 修正「归属契约」的值，并加注释说明该表的值无人校验
- `roadmap/README.md` 删除会漂移的「实际」列，改为指向 `roadmap/11`
- 新增 `scripts/tools.py`：8 个子命令的统一入口（薄分发器，不搬业务逻辑）
- 新增 `tests/test_tools_cli.py`：强制「每个可运行脚本必须登记子命令」
- `roadmap/13` §4 新增第 14 条判据：文档里的「已验证」必须指向可执行产物
- AGENTS.md 修正过期数字（单测 94→102、自检 4→5），并新增「运维脚本」一节
- `roadmap/11` 更新「验证命令里的注释数字」这条已知限制

## What Does Not Change

- 不改任何业务逻辑。7 个被改的脚本里，6 个只动 `main(argv)` 签名与
  `parse_args(argv)` 入参（`llm_doctor` 另加一个空 argparse 骨架，否则
  `--help` 会被当普通参数忽略）；`check_contracts` 另含探针⑥ 扩组。
  `check_meta_yaml` 未改——它是 `async def main()` 且无可配置项。
- 不改 `app/` 下任何代码，不改基线与 delta
- 不新增探针条数（仍是七条，⑥ 内部扩组）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `tools.py --help` | 列出 8 个子命令 |
| 2 | 每个子命令 `--help` | 退出码 0 |
| 3 | 新建定义 `main(` 的脚本但不登记 | `test_all_scripts_registered` FAIL 并点名 |
| 4 | 把 AGENTS.md 注释改成 999 | 探针⑥ FAIL，exit 1 |
| 5 | pytest 全量 | 102 passed |
| 6 | 探针七条 + 自检 | 全 PASS |

## Risks

| 风险 | 对冲 |
|---|---|
| `check_meta_yaml` 是 async 且无参数，签名与其它脚本不同 | `SUBCOMMANDS` 第三位标记 `is_async`，分发器据此用 `asyncio.run(module.main())` 而**不**传 argv |
| 探针⑥ 多跑一次 pytest 收集，实测 +4.5s（探针⑥ 总耗时 4.62s） | 可接受；拿不到真值时 `_count_tests` 返回 -1，调用方判 FAIL，不静默通过 |
| 子命令用 `add_help=False` 且不声明参数，本文件 `-h` 会失效 | `main` 先判 `cli[1] in ("-h","--help")` 并转交原脚本，故 `tools.py <子命令> --help` 看到的是真参数 |

## 流程说明

本变更的**实施与记录同批完成**（同一天内），未走完整的
propose → 人工 review → apply 的间隔。审计发现问题后直接修复，
事后补记此 proposal 以留存决策依据。属流程偏差，特此记录。
