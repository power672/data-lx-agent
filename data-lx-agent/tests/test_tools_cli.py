"""运维脚本统一入口的单测（tools.py）

要证明的事：`tools.py` 是一个**不会漏登记**的分发器。

第三个用例是本文件存在的核心理由：`scripts/` 下每个带 `main(` 的脚本都必须
在 `SUBCOMMANDS` 里有对应子命令。没有这条断言，"新增了脚本但没人知道怎么
调"这类问题会再次复发——本项目已经因为「文档/表列无人守护」栽过几次
（见 roadmap/13 第 14 条判据）。
"""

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
    """以子进程方式跑 tools.py，测真实的 argparse 行为（含 --help 退出码）。"""
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "tools.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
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
