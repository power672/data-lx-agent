"""运维脚本统一入口的单测（tools.py）

要证明的事：`tools.py` 是一个**不会漏登记**的分发器。

第三个用例是本文件存在的核心理由：`scripts/` 下每个带 `main(` 的脚本都必须
在 `SUBCOMMANDS` 里有对应子命令。没有这条断言，"新增了脚本但没人知道怎么
调"这类问题会再次复发——本项目已经因为「文档/表列无人守护」栽过几次
（见 roadmap/13 第 14 条判据）。
"""

import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

SUBCOMMAND_NAMES = ["claim", "migrate", "evidence", "doctor", "meta"]


@pytest.fixture(scope="module")
def tools():
    return pytest.importorskip("tools", reason="tools.py 不可导入，分发器无法校验")


def _run(*args: str) -> subprocess.CompletedProcess:
    """以子进程方式跑 tools.py，测真实的 argparse 行为（含 --help 退出码）。

    判据 15：Windows 下 subprocess.run 必须显式 encoding="utf-8"。
    这里 encoding/errors 早就有了，缺的是 env——**单端设了、另一端没设，
    等于赌子进程恰好只写 ASCII**。现在能过，只是因为断言碰巧不含中文
    （参数字面量、退出码都是 ASCII）。一旦有人给某个子命令加一句中文
    help 文本、或让它 echo 中文错误，父进程这边的解码就会开始吐 \\ufffd，
    而且 text=True 默认 errors='strict' 会直接抛 UnicodeDecodeError。
    PYTHONIOENCODING 管子进程怎么编码，encoding= 管父进程怎么解码。
    """
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "tools.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )


def test_tools_help_lists_all_subcommands(tools):
    """--help 必须列出全部子命令，且每个都带一行说明。"""
    res = _run("--help")
    assert res.returncode == 0, f"--help 应退出 0，实际 {res.returncode}\n{res.stderr}"
    out = res.stdout
    missing = [name for name in SUBCOMMAND_NAMES if name not in out]
    assert not missing, f"--help 未列出子命令：{missing}\n实际输出：\n{out}"
    # 每个子命令都应出现在「子命令名 + 说明」的位置，而不是只在示例里出现
    for name in SUBCOMMAND_NAMES:
        assert tools.SUBCOMMANDS[name][1], f"子命令 {name} 缺少一行说明"


def test_each_subcommand_help_exits_zero(tools):
    """逐个 --help 都要退出 0（说明原脚本真的收到了 --help）。"""
    failed = []
    for name in tools.SUBCOMMANDS:
        res = _run(name, "--help")
        if res.returncode != 0:
            failed.append(f"{name}: exit={res.returncode} stderr={res.stderr.strip()[:200]}")
    assert not failed, "以下子命令 --help 未退出 0：\n" + "\n".join(failed)


def test_all_scripts_registered(tools):
    """关键：scripts/*.py 里每个定义了 main( 的模块都必须有子命令。

    这条防止「新增脚本无人知道」复发：新增脚本却不登记，
    `tools.py --help` 里看不到它，也就没人会用它。
    """
    registered = {module for module, _help, _is_async in tools.SUBCOMMANDS.values()}

    found = set()
    for path in sorted(SCRIPTS_DIR.glob("*.py")):
        if path.name == "tools.py":
            continue  # 分发器自身不需要子命令
        text = path.read_text(encoding="utf-8")
        if "def main(" in text:
            found.add(path.stem)

    unregistered = sorted(found - registered)
    assert not unregistered, (
        "以下脚本定义了 main( 但没有 tools.py 子命令，"
        "请在 SUBCOMMANDS 中登记：\n  " + "\n  ".join(unregistered)
    )

    missing_files = sorted(
        module for module in registered if not (SCRIPTS_DIR / f"{module}.py").is_file()
    )
    assert not missing_files, f"SUBCOMMANDS 登记了不存在的脚本：{missing_files}"


def test_subcommand_main_signatures(tools):
    """契约：每个子命令的 main 都必须接受 argv；async 的还必须是协程函数。

    dispatcher 两条分支都调 `fn(argv)`——sync 分支 `module.main(argv)`，
    async 分支 `asyncio.run(module.main(argv))`。所以「main 接受 argv」
    不是可选项，是分发器能工作的前提。

    这条把隐性契约变成显性断言。它防的是两种具体故障：
    - `async def main()`（无参）：`tools.py <sub> --help` 抛
      TypeError: main() takes 0 positional arguments
    - sync `def main()`（无参）：--help 被静默丢弃，改为直接跑一遍业务
      （fix-cli-params 之前的 check_meta_yaml.py 就是这种）

    不测「参数名必须是 argv」——dispatcher 是位置传参，名字无所谓。
    真正要紧的是「能收下这一个位置参数」，故只断言参数个数与可调用性。
    """
    problems = []
    for name, (module_name, _help, is_async) in tools.SUBCOMMANDS.items():
        try:
            module = __import__(module_name)
        except Exception as exc:  # noqa: BLE001 - 导入失败要报出具体子命令
            problems.append(f"{name}: 导入 {module_name} 失败：{exc!r}")
            continue

        fn = getattr(module, "main", None)
        if fn is None:
            problems.append(f"{name}: {module_name} 没有 main")
            continue
        if not callable(fn):
            problems.append(f"{name}: {module_name}.main 不可调用")
            continue

        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError) as exc:  # pragma: no cover - 内建函数不会有
            problems.append(f"{name}: 无法读取 {module_name}.main 签名：{exc!r}")
            continue

        positional = [
            p
            for p in params.values()
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ]
        if not positional:
            problems.append(
                f"{name}: {module_name}.main 不接受位置参数"
                f"（签名 {inspect.signature(fn)}），dispatcher 传 argv 会 TypeError"
            )

        actual_async = inspect.iscoroutinefunction(fn)
        if is_async and not actual_async:
            problems.append(
                f"{name}: SUBCOMMANDS 登记 is_async=True，但 {module_name}.main "
                "不是 async 函数（asyncio.run 会拿到 int 而非协程）"
            )
        if not is_async and actual_async:
            problems.append(
                f"{name}: SUBCOMMANDS 登记 is_async=False，但 {module_name}.main "
                "是 async 函数（dispatcher 会直接把协程当返回值）"
            )

    assert not problems, "以下子命令的 main 签名与 dispatcher 契约不符：\n  " + "\n  ".join(
        problems
    )
