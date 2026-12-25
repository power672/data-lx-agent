#!/usr/bin/env python
"""运维脚本统一入口（薄分发器）

    uv run python scripts/tools.py --help
    uv run python scripts/tools.py claim --thread X --user U --as A
    uv run python scripts/tools.py migrate --dry-run

为什么需要它：

`scripts/` 下每个脚本都是一等公民，各自有 main 与 argparse。这在只有三五个
脚本时没问题，但脚本数量会涨，而「有哪些运维脚本可用」这件事没有任何地方
能回答——得 `ls scripts/` 再逐个读 docstring。新增脚本时更没人知道要更新
哪份文档（这类「新增了但无人知晓」的问题在本项目已复发多次）。

本文件只做分发，**不搬业务逻辑**：每个子命令都把剩余 argv 原样透传给原脚本
的 `main(argv)`。好处是原脚本仍可独立运行（`python scripts/claim_conversations.py`
照旧可用），而 tools.py 只是多了一个可枚举的入口。

维护约定：`tests/test_tools_cli.py::test_all_scripts_registered` 会枚举
`scripts/*.py` 里所有 `def main(`，断言每个都有对应子命令。新增脚本却不登记
会直接测试失败——这就是「防止新增脚本无人知道」的守门人。
"""

import argparse
import asyncio
import sys
from pathlib import Path

# 保证以 `python scripts/tools.py` 运行时能 import 到 app 包
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# 子命令登记表：name -> (模块名, 一行说明, 是否为 async main)
# 新增脚本时在这里加一行；忘记加会被 test_all_scripts_registered 抓到。
SUBCOMMANDS: dict[str, tuple[str, str, bool]] = {
    "claim": ("claim_conversations", "认领会话归属（单条 / 批量）", False),
    "migrate": ("migrate_add_owner", "表结构迁移：加 owner_id 等列 / 回退", False),
    "migrate-clarify": (
        "migrate_add_clarify",
        "表结构迁移：chat_turn 加 clarify_json / 回退",
        False,
    ),
    "evidence": ("check_evidence", "任务与需求证据校验", False),
    "doctor": ("llm_doctor", "模型端点诊断（不打印 key）", False),
    "meta": ("check_meta_yaml", "元数据 YAML 配置校验", True),
    "contracts": ("check_contracts", "七条契约探针（含 --self-test）", False),
    "properties": ("check_properties", "权限性质测试（注入恒等 / 辖域封闭 / 敏感列）", False),
    "token": ("mint_token", "签发开发用 JWT", False),
    "smoke": ("smoke_query", "走真实 /api/query 的冒烟脚本", False),
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.py",
        description="运维脚本统一入口；各子命令的参数见 tools.py <子命令> --help",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "例：\n"
            "  tools.py claim --thread t1 --user u-admin --as u-ops\n"
            "  tools.py migrate --dry-run\n"
            "  tools.py evidence --change session-ownership\n"
            "  tools.py contracts --self-test\n"
        ),
    )
    subs = parser.add_subparsers(dest="command", metavar="<子命令>")

    for name, (_module, help_text, _is_async) in SUBCOMMANDS.items():
        # 关键：add_help=False 且不声明任何参数，剩余参数全部透传给原脚本。
        # 这样原脚本的 --help 才能生效（若在这里声明参数，argparse 会先拦截
        # --help 并打印本文件的帮助，用户看不到子命令真正的参数）。
        subs.add_parser(name, help=help_text, add_help=False)

    return parser


def _dispatch(command: str, argv: list[str]) -> int:
    """import 对应模块并调用它的 main(argv)。"""
    import importlib

    # 契约：登记为 is_async 的脚本，main 必须接受 argv。
    # 否则 `tools.py <sub> --help` 会 TypeError（曾因 async 分支
    # 不传 argv 而静默丢弃 --help，见 fix-cli-params）。
    # 该契约由 tests/test_tools_cli.py::test_subcommand_main_signatures 守护。
    module_name, _help, is_async = SUBCOMMANDS[command]
    module = importlib.import_module(module_name)
    if is_async:
        # async main 的签名是 main(argv)，argparse 在协程里同步执行，
        # 故用 asyncio.run 包一层。必须把 argv 透传进去，否则子命令的
        # --help 会被丢掉、直接跑一遍校验（曾经如此）。
        return asyncio.run(module.main(argv))
    return module.main(argv)


def main(argv: list[str] | None = None) -> int:
    cli = list(sys.argv[1:] if argv is None else argv)

    # 让 `tools.py <子命令> --help` 走原脚本的帮助，而不是本文件的。
    # 判定：第一个参数是已登记子命令，且其后紧跟 -h/--help。
    if len(cli) >= 2 and cli[0] in SUBCOMMANDS and cli[1] in ("-h", "--help"):
        return _dispatch(cli[0], ["--help"])

    parser = _build_parser()
    if not cli:
        parser.print_help()
        return 2

    # 只解析出子命令名，其余原样交给原脚本；parse_known_args 避免本文件
    # 因不认识子命令参数而报错。
    args, rest = parser.parse_known_args(cli)
    if args.command is None:
        parser.print_help()
        return 2
    return _dispatch(args.command, rest)


if __name__ == "__main__":
    raise SystemExit(main())
