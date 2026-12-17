"""claim 命令行参数的单测（subprocess 层，测用户实际调用时的行为）

要证明的事：`--user` 的必填性随模式变化，而不是无条件必填。

背景：`--all-null-to` 自带目标用户名，此时再要求 `--user` 是多余的；
但 `--thread` 单条模式下归属人只能来自 `--user`，缺了就无法确定归给谁。
两种模式各写一条负向用例，再补一条正向对照——只测"该拒的都拒了"而不测
"该放的能放"，等于只证明了一半：把 `--user` 改成彻底可选、或干脆去掉
`--all-null-to` 的归属人，前两条仍会通过。

⚠️ 用 subprocess 调脚本并断言退出码，不 import 其内部函数。
这些用例要测的是"用户照文档敲命令时会发生什么"，import 函数会绕开
argparse 与 main 分支，测不到真正的失败路径。

`--user` = 归属人（真实 persona，如 u-admin）；
`--as`  = 执行者（运维账号 u-ops，只进审计）。
两者语义不同，这些用例里不写成同一个值——否则"审计主体是第三方"这个点被绕过。
"""

import os
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"


def _run(*args: str) -> subprocess.CompletedProcess:
    """以子进程方式跑 claim_conversations.py，取真实退出码与输出。

    ⚠️ 编码必须**两端都设**，只设一边仍然乱码（2026-12-17 实测）：

    - 子进程 `env` 里 `PYTHONIOENCODING=utf-8`：stdout 是管道时 Python 默认
      按 locale 编码写（Windows 中文环境 = cp936）。不设这个，
      子进程写出去的就是 GBK 字节。
    - 父进程 `encoding="utf-8"`：拿到 GBK 字节却按 utf-8 解 → 满屏 `\\ufffd`。
      设成 cp936 也不可靠：这台机器上若 `PYTHONUTF8=1` 或别的 locale，
      子进程写的又是 utf-8 了。

    两端都钉成 utf-8 后，结果与父进程的环境变量、系统 locale 都无关。
    复现方式：`$env:PYTHONUTF8=$null; $env:PYTHONIOENCODING=$null` 后跑，
    旧代码 2 failed（断言里是 `\\ufffd\\ufffd...` 而不是「不一致」），
    加 env 后 3 passed。

    `errors="replace"` 是兜底：真解不出来也留个能看的串，不要把测试变成
    UnicodeDecodeError——那样连"原始字节是什么"都看不到。
    """
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "claim_conversations.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )


def test_thread_mode_without_user_fails() -> None:
    """--thread 模式缺 --user → 退出码 2，且报错点名"必须给 --user"。

    单条模式没有别的来源能确定归属人；这里若放行，就会拿 None 去写 owner_id。
    """
    result = _run("--thread", "t-x", "--as", "u-ops")

    assert result.returncode == 2, f"期望退出码 2，实际 {result.returncode}"
    assert "必须给 --user" in result.stderr, f"stderr 未点名原因：{result.stderr!r}"


def test_inconsistent_user_and_all_null_to_fails() -> None:
    """--user 与 --all-null-to 不一致 → 退出码 2，报"不一致"。

    两者都表示归属用户。不一致时调用方以为自己指定了 A、实际归给 B 的概率最高，
    所以必须当场中止而不是任选其一。
    """
    result = _run(
        "--all-null-to", "u-admin", "--user", "u-other", "--as", "u-ops"
    )

    assert result.returncode == 2, f"期望退出码 2，实际 {result.returncode}"
    assert "不一致" in (result.stdout + result.stderr), (
        f"未报不一致：stdout={result.stdout!r} stderr={result.stderr!r}"
    )


def test_all_null_to_without_user_succeeds_dry_run() -> None:
    """正向对照：批量模式不给 --user 也应放行（dry-run，不写库）。

    没有这一条，把 `--user` 改回无条件必填、或把 `--all-null-to` 的归属人
    一并删掉，前两条仍会通过——那正好是本次要修的那个 bug。
    dry-run 保证不产生 UPDATE、不写审计，可以安全重复跑。
    """
    result = _run("--all-null-to", "u-admin", "--as", "u-ops", "--dry-run")

    assert result.returncode == 0, (
        f"期望退出码 0（批量模式 --user 可省），实际 {result.returncode}："
        f"stderr={result.stderr!r}"
    )
    assert "u-admin" in result.stdout, f"输出未体现目标归属人：{result.stdout!r}"
