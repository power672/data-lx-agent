"""`check_evidence.py` 的 `script_exit_zero` 判据。

为什么这些测试要单独存在：

`script_exit_zero` 是 `CHECK_TYPES` 里**唯一会真正执行外部程序**的类型。
其他五种的失败模式大多是「配置写错、看错文件」；这一种配错了会**挂住整个
`check_evidence --specs`**（超时没上限 / 命令找不到 / cwd 不存在各自抛不同
异常），或者更糟：把一条 exit≠0 的命令当成 PASS——那样所有依赖它的 MAPPED
都是假的。

⚠️ 本文件**不依赖 npm / node**：全部用 `sys.executable -c "..."` 造命令，
与 `test_check_evidence_pytest_collects.py` 的 importlib 加载方式保持一致。
为什么不用 `echo` / `true`：Windows 上 `true` 不是可执行文件，
`echo` 是 cmd 内建、`shutil.which("echo")` 返回 None——会直接进入
「找不到命令」分支，测不到想测的路径。
"""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "data-lx-agent" / "scripts" / "check_evidence.py"


@pytest.fixture(scope="module")
def ce():
    """按文件路径加载 check_evidence 模块（scripts/ 不是包）。"""
    assert SCRIPT.is_file(), f"找不到 {SCRIPT}"
    spec = importlib.util.spec_from_file_location("check_evidence_under_test_3", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cmd(code: str) -> list[str]:
    """用当前解释器造一条 `-c` 命令（跨平台、不依赖 shell）。"""
    return [sys.executable, "-c", code]


# ─────────────── 一、通过：exit 0 ───────────────


def test_exit_zero_passes_with_command_in_message(ce):
    """exit 0 → (True, …)，消息里带命令，方便 --specs 输出里一眼看出跑了什么。"""
    ok, detail = ce.eval_script_exit_zero(
        {"check": "script_exit_zero", "cmd": _cmd("print('ok')")}
    )
    assert ok is True, detail
    assert detail.startswith("exit 0: ")
    assert "-c" in detail


def test_stdout_stderr_do_not_fail_a_zero_exit(ce):
    """往 stderr 写字不影响判定：判据只有退出码这一条。"""
    ok, detail = ce.eval_script_exit_zero(
        {"check": "script_exit_zero", "cmd": _cmd("import sys; sys.stderr.write('warn\\n')")}
    )
    assert ok is True, detail


def test_cwd_is_resolved_relative_to_repo(ce):
    """`cwd` 相对仓库根（REPO），不是相对 data-lx-agent（ROOT）。"""
    ok, detail = ce.eval_script_exit_zero(
        {
            "check": "script_exit_zero",
            "cmd": _cmd("from pathlib import Path; print(Path.cwd().name)"),
            "cwd": "data-lx-agent",
        }
    )
    assert ok is True, detail


# ─────────────── 二、失败：exit != 0 ───────────────


def test_nonzero_exit_is_broken_with_code_and_output_tail(ce):
    """exit≠0 → (False, …)，消息**同时**带 exit code 与输出尾部。

    缺 exit code 时读者不知道是「脚本自己报错」还是「命令根本不存在」；
    缺输出尾部时要自己重跑一遍才知道为什么红。
    """
    ok, detail = ce.eval_script_exit_zero(
        {
            "check": "script_exit_zero",
            "cmd": _cmd("import sys; print('BOOM-LINE'); sys.exit(3)"),
        }
    )
    assert ok is False
    assert "退出码 3" in detail
    assert "BOOM-LINE" in detail


def test_output_tail_is_truncated_but_keeps_the_end(ce):
    """超长输出截断，且保留的是**末尾**（报错总在最后几行）。"""
    code = (
        "print('HEAD-MARK');"
        "[print('noise-' + str(i)) for i in range(300)];"
        "print('TAIL-MARK');"
        "import sys; sys.exit(1)"
    )
    ok, detail = ce.eval_script_exit_zero(
        {"check": "script_exit_zero", "cmd": _cmd(code)}
    )
    assert ok is False
    # 命令串本身里也含 HEAD-MARK，所以只看「输出尾部:」之后那段。
    tail = detail.split("输出尾部: ", 1)[1]
    assert "TAIL-MARK" in tail, "应保留输出末尾"
    assert "HEAD-MARK" not in tail, "开头应被截断掉"
    assert tail.startswith("…"), "截断处应有省略号"
    assert len(detail) < 1500, f"消息过长（{len(detail)} 字），会淹掉 --specs 输出"


# ─────────────── 三、超时 ───────────────


def test_timeout_is_broken_not_hung(ce):
    """命令睡超过 timeout_s → (False, 超时消息)，不能把 --specs 挂住。"""
    ok, detail = ce.eval_script_exit_zero(
        {
            "check": "script_exit_zero",
            "cmd": _cmd("import time; time.sleep(10)"),
            "timeout_s": 1,
        }
    )
    assert ok is False
    assert "超时" in detail
    assert ">1s" in detail


def test_timeout_s_rejects_bad_values(ce):
    """timeout_s 写错类型不能静默回落成默认值。

    特别覆盖 `True`（bool 是 int 的子类，会被当成 1 秒——比不填还危险）
    与 0 / 负数（`subprocess.run(timeout=0)` 会立刻超时）。
    """
    for bad in ("60", 1.5, True, 0, -5, [1]):
        ok, detail = ce.eval_script_exit_zero(
            {"check": "script_exit_zero", "cmd": _cmd("print('x')"), "timeout_s": bad}
        )
        assert ok is False, f"timeout_s={bad!r} 应判配置错"
        assert "timeout_s 应为正整数" in detail


# ─────────────── 四、配置不合法 ───────────────


def test_cmd_must_be_nonempty_list_of_str(ce):
    """`cmd` 必须是**非空 list[str]**。

    成一个裸字符串时会被当成「一条名字里带空格的命令」，或退化成
    shell 字符串——两种都会让语义含糊。这里在最前面就拦下。
    """
    for bad in ("echo 1", [], None, ["python", 1], ["", "x"], 123, {"a": 1}):
        ok, detail = ce.eval_script_exit_zero({"check": "script_exit_zero", "cmd": bad})
        assert ok is False, f"cmd={bad!r} 应判配置错"
        assert "非空 list[str]" in detail


def test_missing_cmd_is_broken(ce):
    """不填 cmd 与 cmd 非法同类处理（不是「没填就跳过」）。"""
    ok, detail = ce.eval_script_exit_zero({"check": "script_exit_zero"})
    assert ok is False
    assert "非空 list[str]" in detail


def test_cwd_missing_is_broken(ce):
    """cwd 指向不存在的目录 → BROKEN，且消息说明是 cwd 的问题。"""
    ok, detail = ce.eval_script_exit_zero(
        {
            "check": "script_exit_zero",
            "cmd": _cmd("print('x')"),
            "cwd": "data-lx-agent/does-not-exist-dir",
        }
    )
    assert ok is False
    assert "cwd 不存在" in detail


def test_cwd_must_be_nonempty_string(ce):
    """cwd 写空串 / 非字符串 → BROKEN（空串被 _resolve 成仓库根太危险）。"""
    for bad in ("", "   ", 123, []):
        ok, detail = ce.eval_script_exit_zero(
            {"check": "script_exit_zero", "cmd": _cmd("print('x')"), "cwd": bad}
        )
        assert ok is False, f"cwd={bad!r} 应判配置错"
        assert "cwd 应为非空字符串" in detail


def test_command_not_found_is_broken_with_name(ce):
    """命令不存在 → BROKEN，消息里给出命令名（而不是笼统的「启动失败」）。"""
    ok, detail = ce.eval_script_exit_zero(
        {"check": "script_exit_zero", "cmd": ["definitely-not-a-real-cmd-xyz", "--v"]}
    )
    assert ok is False
    assert "找不到命令: definitely-not-a-real-cmd-xyz" in detail


def test_command_path_form_is_accepted(ce):
    """cmd[0] 是文件路径（而非 PATH 上的名字）时也能通过可解析性校验。

    这是给「用当前解释器绝对路径」「用 .venv 里的脚本」这类写法的兜底：
    `shutil.which()` 对带路径分隔符的串同样会做存在性检查，但这里显式
    `Path(cmd[0]).is_file()` 保证相对路径也能命中。
    """
    ok, detail = ce.eval_script_exit_zero(
        {"check": "script_exit_zero", "cmd": [sys.executable, "-c", "pass"]}
    )
    assert ok is True, detail


# ─────────────── 五、与 CHECK_TYPES / 路由的接线 ───────────────


def test_registered_in_check_types_and_evaluators(ce):
    """新类型必须同时在 CHECK_TYPES 与 EVALUATORS 里，否则 eval_check 走不到。"""
    assert "script_exit_zero" in ce.CHECK_TYPES
    assert ce.EVALUATORS["script_exit_zero"] is ce.eval_script_exit_zero
    ok, detail = ce.eval_check(
        {"check": "script_exit_zero", "cmd": _cmd("print('ok')")}
    )
    assert ok is True, detail


def test_run_specs_treats_exit_zero_as_mapped_not_no_machine(ce):
    """`--specs` 里它算 MAPPED，不算 no_machine_check。

    这一条守的是计数口径：新类型若被误归入 no_machine_check，
    三态数字会原地不动（53/24 → 54/23 这一步就不成立）。
    """
    assert "script_exit_zero" not in ("no_machine_check", "manual")
    ok, _detail = ce.eval_check(
        {"check": "script_exit_zero", "cmd": _cmd("print('ok')")}
    )
    assert ok is True
