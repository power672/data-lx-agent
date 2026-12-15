# Tasks

## 1. 冒烟命令

- [x] 1.1 AGENTS.md 的冒烟命令改为「先签 token，再带两参数 + --token」
- [x] 1.2 逐条核对其余验证命令与脚本签名，不符的一并修

核对清单：pytest / check_contracts / self-test / mint_token /
check_graph_manifest / llm_doctor / eval / smoke / npm build

## 2. claim 参数

- [x] 2.1 `--user` 改为 required=False
- [x] 2.2 main 里加两条校验：`--thread` 模式缺 `--user` → 报错；
`--user` 与 `--all-null-to` 不一致 → 报错
- [x] 2.3 grep 全仓确认无其它调用点依赖 `--user` 必填
- [x] 2.4 补 3 条测试（新建 tests/test_claim_args.py；含 1 条正向对照）：
① `--thread t-x --as u-ops`（缺 --user）→ 退出码 2，stderr 含「必须给 --user」
② `--all-null-to u-admin --user u-other --as u-ops` → 退出码 2，含「不一致」
③ `--all-null-to u-admin --as u-ops --dry-run` → 退出码 0
⚠️ 用 subprocess 调脚本并断言退出码，不 import 其内部函数——
要测的是"用户实际调用时的行为"

> `--user` 是归属人（真实 persona，如 u-admin）；
> `--as` 是执行者（运维账号 u-ops，只进审计）。
> 两者语义不同，测试里不要写成同一个值——否则「审计主体是第三方」这个点被绕过。

⚠️ 新增 3 条测试后，须同步 AGENTS.md 的 `# 守卫单测（102 条）` → 105；
   探针⑥ 会从 AGENTS.md 抽这个数并与 pytest 收集数比对，不改必红。

- [x] 2.5 给 `check_meta_yaml.py` 补 argparse（只为 `--help` 生效）
验收：`tools.py meta --help` 打印用法并 exit 0；`tools.py meta` 仍执行校验

- [x] 2.6 加结构性测试 `test_subcommand_main_signatures`：
遍历 `SUBCOMMANDS`，断言每个 `main` 都接受至少 1 个位置参数；
登记 `is_async` 的还必须是协程函数
验收：阳性对照——把某个 async 脚本改成无参 `main` → 该测试 FAIL 并点名
理由：dispatcher 的 sync 分支调 `fn(argv)`、async 分支调
`asyncio.run(fn(argv))`——**两者都要求 main 接受 argv**。
新增脚本若写成 `def main()` 或 `async def main()`，
会出现「--help 被丢」或「TypeError: takes 0 positional arguments」。
这条测试把隐性契约变成显性断言。

## 3. 验收

- [x] 3.1 proposal 的 6 条验收逐条跑通
- [x] 3.2 pytest 无回归（106）/ 探针七条 PASS / 自检 PASS

> 「归档」不列入 tasks——归档执行时 tasks.md 正在被冻结，
> 归档后进 archive/ 不可手改，该项永远勾不上（`retire-status-markers` 即 0/13）。
> 归档后要做的事（探针七条、自检）记在 verification.md 里。

