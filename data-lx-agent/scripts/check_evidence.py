"""统一证据校验：任务的打勾是否属实，需求是否有验证映射

两个作用域，共用一个 check 类型词表：

  --change <id>   任务级：tasks.md 的勾 vs tasks.evidence.yaml 的证据
  --specs         需求级：specs/*/spec.md 的 Requirement vs spec_verifiers.yaml

为什么要有这个脚本：

`tasks.md` 的勾是**人写的**，写下 `[x]` 不代表那件事真的做了。
`retire-status-markers` 的教训是「状态是派生量，不是书写量」——
同一原则适用于任务进度：勾选应当由一个可执行的检查来支撑，
而不是靠自觉。本脚本把每条勾翻译成一条机器可判定的断言。

--change 的四态：

  OK     有证据且通过，已勾
  STALE  有证据且通过，未勾        → 做了没打勾（进度落后于事实）
  LIE    有证据但失败，已勾        → 打勾了但没做到（最危险）
  TODO   有证据但失败，未勾        → 还没做（正常状态）
  MANUAL check=manual，无法自动判定，单独列出，不计入四态

--specs 的三态：

  MAPPED   有映射且验证通过
  BROKEN   有映射但验证失败
  UNMAPPED 无映射

退出码：
  --change  有 LIE 或 STALE → 1
  --specs   有 BROKEN → 1（UNMAPPED 暂不致命，由 spec-traceability 逐步补齐）

用法：
    cd data-lx-agent
    uv run python scripts/check_evidence.py --change session-ownership
    uv run python scripts/check_evidence.py --specs
    uv run python scripts/check_evidence.py --change session-ownership --specs
"""

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

import yaml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.conf.app_config import app_config  # noqa: E402

REPO = ROOT.parent
CHANGES = REPO / "openspec" / "changes"
SPECS = REPO / "openspec" / "specs"
SPEC_VERIFIERS = REPO / "openspec" / "spec_verifiers.yaml"

CHECK_TYPES = {
    "sql",
    "file_exists",
    "file_contains",
    "pytest_collects",
    "script_exit_zero",
    "manual",
    "no_machine_check",
}

# `script_exit_zero` 的默认超时（秒）。给足余量：`uv run` 首次拉起环境、
# `npm run test` 起 vitest 都要几秒到十几秒，60s 在慢机器上容易出现假超时。
# 该值只是兜底，条目里可用 `timeout_s` 覆盖。
DEFAULT_SCRIPT_TIMEOUT_S = 120

# BROKEN 消息里附带的输出尾部长度上限（字符）。
# 截断是必须的：一个失败的测试/脚本可能吐出几百行，整段拼进 `--specs`
# 输出会把其他条目的 BROKEN 行淹掉，反而更难排查。
SCRIPT_OUTPUT_TAIL_MAX = 400

# `no_machine_check` 的两个必填字段，以及 reason 的最小长度。
# 为什么要有长度下限：写成 `reason: 无` / `reason: 做不了` 同样能过，
# 那就退化成 `manual` 的老问题（「有归属、无判据」），本次变更等于白做。
# 20 字（Python len，中文算 1）约等于一句完整的话，
# 足够逼出「属于三类里的哪一类 + 为什么不打算做」这两个信息。
NO_MACHINE_CHECK_REQUIRED = ("reason", "owner")
NO_MACHINE_CHECK_MIN_REASON = 20



# ─────────────────────────── 证据求值 ───────────────────────────


def _resolve(path_str: str) -> Path:
    """证据里的路径一律相对仓库根目录。"""
    p = Path(path_str)
    return p if p.is_absolute() else (REPO / p)


def eval_sql(check: dict) -> tuple[bool, str]:
    """跑一条 SQL 取单值，与 expect 比对。"""
    query = check.get("query")
    expect = check.get("expect")
    if not query:
        return False, "缺少 query"

    async def _run():
        cfg = app_config.db_chat
        url = (
            f"mysql+asyncmy://{cfg.user}:{cfg.password}"
            f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
        )
        engine = create_async_engine(url, pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(query))
                return result.scalar_one()
        finally:
            await engine.dispose()

    try:
        actual = asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - 证据失败即失败，不吞异常信息
        return False, f"SQL 执行失败: {type(exc).__name__}: {exc}"

    ok = str(actual) == str(expect)
    return ok, f"实际={actual} 期望={expect}"


def eval_file_exists(check: dict) -> tuple[bool, str]:
    path = check.get("path")
    if not path:
        return False, "缺少 path"
    p = _resolve(path)
    if p.is_dir():
        return True, f"目录存在: {path}"
    if p.is_file():
        return True, f"文件存在: {path}"
    return False, f"文件不存在: {path}"


def eval_file_contains(check: dict) -> tuple[bool, str]:
    path = check.get("path")
    needle = check.get("contains")
    if not path or not needle:
        return False, "缺少 path 或 contains"
    p = _resolve(path)
    if not p.is_file():
        return False, f"文件不存在: {path}"
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, f"读取失败: {exc}"
    if needle in content:
        return True, f"含 '{needle}'"
    return False, f"不含 '{needle}': {path}"


def _parse_collected_nodes(output: str) -> list[str]:
    """从 `pytest --collect-only -q` 的输出里抠出节点 ID 列表。

    `-q` 的输出形如（每行一个节点，行首是相对 rootdir 的文件路径）：

        tests/test_sql_guard.py::test_allows_readonly[SELECT SUM(x) FROM t]
        tests/test_sql_guard.py::test_rejects[]
        tests/test_cls.py::TestK::test_a[1]

    解析时**不依赖行首的文件路径前缀**——collect 输出的是相对 rootdir 的路径，
    而 mapping 里写的是仓库相对路径（`data-lx-agent/tests/...`），两者对不上是常态，
    强行比对只会制造假 BROKEN。文件段只用于「用户显式给了 path::name 时」的宽松后缀校验。

    非节点行（`=` 分隔线、空行、`N tests collected in ...`、`no tests ran`）一律跳过。
    """
    nodes: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or "::" not in line:
            continue
        if line.startswith("=") or " tests collected" in line or "no tests ran" in line:
            continue
        nodes.append(line)
    return nodes


def _tail_match(short: str, long: str) -> bool:
    """`short` 是否是 `long` 的路径后缀（按段比对，统一分隔符）。

    用于 `path::node` 里的 path 段：用户可能写 `tests/test_x.py`，
    也可能写 `data-lx-agent/tests/test_x.py`，都该命中。

    `./` 前缀与重复斜杠先折掉（`./a/b.py` 与 `a/b.py` 是同一条路径）；
    `..` **不折**——它意味着「跳出当前段」，按后缀比对已无法表达，
    直接判不匹配（宁可报「不一致」让人看一眼，也不猜它想指哪）。
    """
    def _segs(s: str) -> list[str]:
        return [seg for seg in s.replace("\\", "/").split("/") if seg and seg != "."]

    a = _segs(short)
    b = _segs(long)
    if ".." in a or ".." in b:
        return False
    if not a or len(a) > len(b):
        return False
    return a == b[-len(a):]


def _node_matches(collected_node: str, wanted: str) -> bool:
    """收集到的节点是否就是 `wanted` 这一条。

    匹配规则（`wanted` 只给测试函数名时）：
      取收集节点的**最后一段**（`::` 之后），去掉 parametrize 的 `[...]` 后
      与 `wanted` 逐字相等。
    于是三种形态都算命中——**parametrize 展开要算命中**，这是本变更的关键：
      `tests/x.py::test_rejects[SELECT 1; DROP...]` → base `test_rejects` ✓
      `tests/x.py::test_rejects[]`                  → base `test_rejects` ✓
      `tests/x.py::TestK::test_a[1]`                → base `test_a`       ✓
    """
    last = collected_node.split("::")[-1]
    base = last.split("[", 1)[0]
    return base == wanted


def _split_node_id(spec: str) -> tuple[str | None, str]:
    """把用户写的 node_id 拆成 (path 段 or None, 测试名段)。

    ⚠️ 不能用 `rsplit('::', 1)`：类方法的节点 ID 是
    `path::TestK::test_a`，rsplit 会把 `path::TestK` 当成 path 段。
    文件路径本身不含 `::`，所以以**第一个** `::` 为界，最后一段留作测试名段。
    """
    parts = spec.split("::")
    if len(parts) < 2:
        return None, spec
    return (parts[0] or None), parts[-1]


def eval_pytest_collects(check: dict) -> tuple[bool, str]:
    """只收集不执行：确认目标文件/目录里有可收集的测试。

    三个字段，后两个**可选**，都不填时行为与加它们之前逐字一致：

      path      必填，要收集的文件/目录
      min_tests 可选，断言「收集到 ≥ N 个测试」
      node_ids  可选，逐个断言这些节点存在于收集结果里
                （元素可为 `test_x` 或 `path::test_x`）

    为什么要有这两个字段（2026-12-29 实数统计）：67 条已登记映射里
    `pytest_collects` 类 18 条，其中 12 条（66.7%）指向被多条共享的文件，
    而「收集数 > 0」这个判据对共享文件是**共享的一份弱证明**——
    删掉其中任一条测试，几条映射照样全 PASS。`min_tests` 治「不锁条数」，
    `node_ids` 治「不锁哪一条」。
    """
    path = check.get("path")
    if not path:
        return False, "缺少 path"
    p = _resolve(path)
    if not p.exists():
        return False, f"不存在: {path}"

    # ── 字段校验：写错类型要报配置错，不能当成「没填」静默降级 ──
    #
    # `min_tests: N` —— 断言「该文件收集到 ≥ N 个测试」。
    #
    # 它治的是「不锁条数」：`path` 上只压一条映射时，删掉该文件里任意一条测试，
    # 「收集数 > 0」照样成立，映射照样 PASS。填了 min_tests 才会红。
    #
    # ⚠️ 用它之前先想清楚它的**固有代价**，这是它至今一条配置都没用上的原因：
    #   · 是「≥」不是「=」，所以**合法新增**测试不用改它（这是对的方向）；
    #   · 但**合法删除**一个不再需要的测试，它会假 BROKEN——
    #     一条「清理死代码」的提交会让某个基线需求突然变红，而那条需求
    #     其实一点没退化。这个误报没有自动区分手段。
    # 故写 min_tests 时必须在 note 里说明「为什么是这个数」，
    # 否则下一个人看到 BROKEN 只会以为是测试丢了，删掉 min_tests 了事——
    # 那等于把刚加上的判据又拆了，且没人会记得曾经有过。
    #
    # 优先用 `node_ids`：它点名「哪一条」，天然免疫「合法删别的测试」，
    # 只在被点名的那个测试消失时才红，不会误报。两者可同时给（都要成立）。
    min_tests = check.get("min_tests")
    if min_tests is not None:
        # bool 是 int 的子类，`min_tests: true` 会被当成 1，这里显式排除。
        # 不排的话一个手滑就把「至少 N 条」降级成「至少 1 条」——比不填还危险：
        # 不填时判据是「> 0」，写 true 之后判据是「≥ 1」，两者等价却看起来更严格。
        if isinstance(min_tests, bool) or not isinstance(min_tests, int):
            return False, f"min_tests 应为整数，实际是 {type(min_tests).__name__}"
        if min_tests < 0:
            return False, f"min_tests 不能为负: {min_tests}"

    # `node_ids: [test_x | path::test_x, ...]` —— 逐个断言节点存在于收集结果里。
    # 它同时治「不支持节点 ID」与「多条映射共享一个文件时证据强度共享」：
    # 5 条映射压在同一个文件上时，删掉其中一条只会让**点名它的那条**红。
    node_ids = check.get("node_ids")
    if node_ids is not None:
        if not isinstance(node_ids, list) or not all(
            isinstance(x, str) and x.strip() for x in node_ids
        ):
            return False, "node_ids 应为非空字符串列表"

    import subprocess

    # ⚠️ 判据 15：Windows 下 subprocess.run 必须显式 encoding="utf-8"。
    # 这里比别处更危险——下面 `tail` 会把子进程输出的最后一行拼进失败消息，
    # 而 pytest --collect-only 的输出里带测试文件路径与用例名（含中文），
    # 不设 encoding 时：
    #   ① 失败路径上 tail 变成一串 \ufffd，报「收集失败: \ufffd\ufffd…」，
    #      看不出到底哪条用例收集炸了；
    #   ② 更糟的是 `text=True` 默认 errors='strict'，解码一失败直接抛
    #      UnicodeDecodeError——「收集失败」变成「脚本崩溃」，check_evidence
    #      自己挂了，出问题的那条 spec 反而失去诊断信息。
    # errors="replace" 让 ② 退化成 ①：宁可看到乱码，也不要脚本崩。
    # env 里的 PYTHONIOENCODING 管**子进程怎么编码**，encoding= 管**父进程怎么
    # 解码**，两端都要设（2026-12-17 实测：只设一端仍然乱码）。
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(p), "--collect-only", "-q"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        tail = out.strip().splitlines()[-1] if out.strip() else "无输出"
        return False, f"收集失败: {tail}"
    m = re.search(r"(\d+) tests? collected", out)
    if not m or int(m.group(1)) == 0:
        # 给了 node_ids 时，「0 个测试」等价于「第一条 node_id 就不在」——
        # 报后者对读者更有用（它直接指出缺的是哪一条）。
        if node_ids:
            first = node_ids[0]
            return False, f"{first} 未在收集结果中找到（该文件收集到 0 项）"
        return False, "收集到 0 个测试"

    total = int(m.group(1))
    base_msg = f"收集到 {total} 个测试"

    if min_tests is not None and total < min_tests:
        return False, f"{base_msg}，少于 min_tests={min_tests}（差了 {min_tests - total} 条）"

    if node_ids:
        collected = _parse_collected_nodes(out)
        for spec in node_ids:
            want_path, name = _split_node_id(spec.strip())
            if want_path is not None:
                # 用户显式给了 path 段：先宽松校验它确实指向本次收集的文件
                if not _tail_match(want_path, str(p)) and not _tail_match(
                    want_path, path
                ):
                    return False, (
                        f"{spec} 的 path 段与 check 的 path 不一致："
                        f"{want_path} vs {path}"
                    )
            if not any(_node_matches(node, name) for node in collected):
                return False, (
                    f"{spec} 未在收集结果中找到（该文件收集到 {total} 项）"
                )
        return True, f"{base_msg}；node_ids {len(node_ids)}/{len(node_ids)} 命中"

    if min_tests is not None:
        return True, f"{base_msg}（≥ min_tests={min_tests}）"

    return True, base_msg



def eval_script_exit_zero(check: dict) -> tuple[bool, str]:
    """跑一条外部命令，断言退出码为 0。

    字段：
      cmd        必填，非空 list[str]（⚠️ 不是 shell 字符串，见下）
      cwd        可选，工作目录，相对仓库根（REPO）
      timeout_s  可选，超时秒数（正整数），默认 DEFAULT_SCRIPT_TIMEOUT_S
      note/owner 可选，说明性字段（照旧，不参与求值）

    为什么必须有这个类型（2026-12-30）：
    `CHECK_TYPES` 原有 6 种（sql / file_exists / file_contains / pytest_collects
    / manual / no_machine_check）都不表达「有个脚本，判据就是它 exit 0」。
      · `pytest_collects` 只 `--collect-only`，**不执行**测试——把
        `check_graph_manifest.py` 或 vitest 塞进去，收集成功但根本没跑；
      · `file_exists` / `file_contains` 只能看字面，不能表达「跑起来成立」；
      · `no_machine_check` 是「有判据但类型不支持」的临时归宿——口径失真：
        判据明明存在且能跑，却被记成「无机械验证」。

    为什么 cmd 一定要 list[str]、不用 shell=True：
      · 不做字符串拼接，就没有引号/转义/注入问题（路径里的空格、中文原样得到）；
      · Windows 与 POSIX 下同一份配置都能跑（shell 语义两边不一样）；
      · 找不到命令时报的是「找不到命令: xxx」这种具体信息，而不是
        shell 返回的一段 127/不是内部或外部命令 的平台差异输出。

    ⚠️ 判据在 subprocess 里的调用约定（见 eval_pytest_collects 的判据 15）：
    Windows 下必须显式 encoding="utf-8" + errors="replace"，且子进程 env 带
    PYTHONIOENCODING=utf-8——父进程怎么解码 + 子进程怎么编码，两端都要设。
    """
    import shutil
    import subprocess

    cmd = check.get("cmd")
    # 字符串拒掉：那会被当成「把一个长命令名字」来查，或者在别的实现里变成
    # shell 字符串。这里明确要求 list[str]，写法歧义在配置层就拦住。
    if (
        not isinstance(cmd, list)
        or not cmd
        or not all(isinstance(x, str) and x != "" for x in cmd)
    ):
        return False, (
            "script_exit_zero 的 cmd 应为非空 list[str]（不是 shell 字符串），"
            f"实际是 {type(cmd).__name__}: {cmd!r}"
        )

    cwd_raw = check.get("cwd")
    if cwd_raw is None:
        cwd = ROOT
    else:
        if not isinstance(cwd_raw, str) or not cwd_raw.strip():
            return False, f"cwd 应为非空字符串，实际是 {cwd_raw!r}"
        cwd = _resolve(cwd_raw)
        if not cwd.is_dir():
            return False, f"cwd 不存在: {cwd_raw}"

    timeout_s = check.get("timeout_s", DEFAULT_SCRIPT_TIMEOUT_S)
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or timeout_s <= 0:
        return False, f"timeout_s 应为正整数，实际是 {timeout_s!r}"

    # 命令可解析性：绝对/相对路径的文件，或 PATH 上的可执行名。
    # 不做这一步时，Windows 上 subprocess 抛 FileNotFoundError 会被下面的
    # OSError 兜底成一句笼统的「启动失败」，分不清是「名字写错」还是
    # 「环境里没装 npm / uv」——这两件事的修法完全不同。
    exe0 = cmd[0]
    if not (Path(exe0).is_file() or shutil.which(exe0)):
        return False, f"找不到命令: {exe0}"

    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + (exc.stderr or "")
        if isinstance(out, bytes):
            out = out.decode("utf-8", errors="replace")
        return False, (
            f"脚本超时（>{timeout_s}s）: {' '.join(cmd)}"
            + _output_tail(out)
        )
    except OSError as exc:
        return False, f"脚本启动失败: {type(exc).__name__}: {exc}"

    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        return False, (
            f"脚本退出码 {proc.returncode}: {' '.join(cmd)}" + _output_tail(out)
        )
    return True, f"exit 0: {' '.join(cmd)}"


def _output_tail(out: str, max_len: int = SCRIPT_OUTPUT_TAIL_MAX) -> str:
    """把脚本输出压成一行尾部摘要，附在 BROKEN 消息后（截断，空则标注）。

    取的是**末尾**而不是开头：报错信息（栈尾、断言失败行、`exit code`）
    几乎总在最后几行，开头多半是启动日志。
    """
    text = out.strip()
    if not text:
        return "（无输出）"
    tail = " | ".join(line.strip() for line in text.splitlines() if line.strip())
    if len(tail) > max_len:
        tail = "…" + tail[-max_len:]
    return "；输出尾部: " + tail


def eval_no_machine_check(check: dict) -> tuple[bool, str]:
    """「明确声明无法机械验证」的检查器。

    它**不做任何外部校验**，只校验声明本身是否完整。这不是偷懒，是本变更
    的核心设计：『无法验证』必须是一个**需要写理由才能占据的状态**，
    而不是「随便写个条目就算映射」或「干脆不登记、混进 UNMAPPED」。

    三种状态因此变得可区分：
      · MAPPED           —— 有机械判据，且判据现在成立；
      · no_machine_check —— 有归属、有理由、明确不做机械判据（且**看得见**）；
      · UNMAPPED         —— 没人认领（这才是欠账）。

    缺 reason / owner / reason 太短，一律判 BROKEN，而不是判「通过」——
    否则任何一个手滑删字段的动作都会让覆盖率悄悄变好看。
    """
    for field in NO_MACHINE_CHECK_REQUIRED:
        value = check.get(field)
        if not isinstance(value, str) or not value.strip():
            return False, f"no_machine_check 缺少 {field}（必填）"
    reason = str(check["reason"]).strip()
    if len(reason) < NO_MACHINE_CHECK_MIN_REASON:
        return False, (
            f"no_machine_check 的 reason 太短（{len(reason)} 字 < "
            f"{NO_MACHINE_CHECK_MIN_REASON} 字），无法据此判断为何不做机械验证"
        )
    return True, f"no_machine_check（owner={str(check['owner']).strip()}）"


EVALUATORS = {
    "sql": eval_sql,
    "file_exists": eval_file_exists,
    "file_contains": eval_file_contains,
    "pytest_collects": eval_pytest_collects,
    "script_exit_zero": eval_script_exit_zero,
    "no_machine_check": eval_no_machine_check,
}


def eval_check(check: dict) -> tuple[bool, str]:
    kind = check.get("check")
    if kind not in CHECK_TYPES:
        return False, f"未知 check 类型: {kind}"
    if kind == "manual":
        # `manual` 是 no_machine_check 的旧写法：有归属、无判据、无理由。
        # 保留兼容（历史变更的 tasks.evidence.yaml 里在用），
        # 但 spec_verifiers.yaml 的新条目一律用 no_machine_check。
        # ⚠️ 不要顺手把 manual 改成走 eval_no_machine_check——
        # 那会让所有历史 tasks.evidence.yaml 立刻 BROKEN。
        return True, "manual"
    return EVALUATORS[kind](check)


# ─────────────────────────── 解析 tasks.md ───────────────────────────

TASK_RE = re.compile(r"^- \[([ xX])\]\s+(\d+\.\d+)\s")


def parse_tasks(tasks_md: Path) -> dict[str, bool]:
    """返回 {编号: 是否已勾}。"""
    result: dict[str, bool] = {}
    for line in tasks_md.read_text(encoding="utf-8").splitlines():
        m = TASK_RE.match(line)
        if m:
            result[m.group(2)] = m.group(1).lower() == "x"
    return result


# ─────────────────────────── 作用域一：--change ───────────────────────────


def run_change(change_id: str) -> int:
    change_dir = CHANGES / change_id
    tasks_md = change_dir / "tasks.md"
    evidence_yaml = change_dir / "tasks.evidence.yaml"

    print(f"── 任务级证据：{change_id} ──")
    if not tasks_md.is_file():
        print(f"✗ 找不到 {tasks_md.relative_to(REPO)}")
        return 1
    if not evidence_yaml.is_file():
        print(f"✗ 找不到 {evidence_yaml.relative_to(REPO)}")
        return 1

    checked = parse_tasks(tasks_md)
    try:
        data = yaml.safe_load(evidence_yaml.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        print(f"✗ {evidence_yaml.relative_to(REPO)} YAML 解析失败: {exc}")
        return 1
    evidence = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(evidence, dict):
        print(f"✗ {evidence_yaml.relative_to(REPO)} 缺少 `tasks` 字典")
        return 1

    print(f"tasks.md 共 {len(checked)} 项；证据 {len(evidence)} 条")
    print()

    counts = {"OK": 0, "STALE": 0, "LIE": 0, "TODO": 0, "MANUAL": 0}
    bad: list[tuple[str, str, str]] = []
    manual: list[tuple[str, str]] = []
    only_in_tasks = sorted(set(checked) - set(evidence), key=_num_key)
    only_in_evidence = sorted(set(evidence) - set(checked), key=_num_key)

    for tid in sorted(evidence, key=_num_key):
        check = evidence[tid] or {}
        done = checked.get(tid, False)
        if check.get("check") == "manual":
            counts["MANUAL"] += 1
            manual.append((tid, check.get("note", "")))
            continue
        ok, detail = eval_check(check)
        if ok and done:
            state = "OK"
        elif ok and not done:
            state = "STALE"
            bad.append((tid, state, f"{detail}（证据成立但未勾）"))
        elif not ok and done:
            state = "LIE"
            bad.append((tid, state, f"{detail}（已勾但证据不成立）"))
        else:
            state = "TODO"
        counts[state] += 1

    order = ["OK", "STALE", "LIE", "TODO"]
    for state in order:
        rows = [b for b in bad if b[1] == state]
        if state in ("OK", "TODO"):
            print(f"  {state:<5} {counts[state]:>3} 项")
        else:
            print(f"  {state:<5} {counts[state]:>3} 项" + ("   ⚠" if rows else ""))
            for tid, _, why in rows:
                print(f"        {tid:<5} {why}")
    print(f"  MANUAL {counts['MANUAL']:>2} 项（不自动校验）")
    for tid, note in manual:
        print(f"        {tid:<5} {note}")

    if only_in_tasks:
        print()
        print(f"  ⚠ tasks.md 有、证据缺（按 UNMAPPED 处理）: {', '.join(only_in_tasks)}")
    if only_in_evidence:
        print()
        print(f"  ⚠ 证据有、tasks.md 无此编号: {', '.join(only_in_evidence)}")

    print()
    failed = counts["LIE"] + counts["STALE"]
    if failed:
        print(f"[check_evidence] FAIL：{counts['LIE']} LIE / {counts['STALE']} STALE")
        return 1
    print("[check_evidence] PASS（无 LIE、无 STALE）")
    return 0


def _num_key(tid: str):
    try:
        a, b = tid.split(".")
        return (int(a), int(b))
    except (ValueError, AttributeError):
        return (999, 999)


# ─────────────────────────── 作用域二：--specs ───────────────────────────

REQ_RE = re.compile(r"^### Requirement:\s*(.+?)\s*$")


def parse_requirements() -> list[tuple[str, str]]:
    """返回 [(能力名, Requirement 标题), ...]。"""
    out: list[tuple[str, str]] = []
    for spec_md in sorted(SPECS.glob("*/spec.md")):
        cap = spec_md.parent.name
        for line in spec_md.read_text(encoding="utf-8").splitlines():
            m = REQ_RE.match(line)
            if m:
                out.append((cap, m.group(1)))
    return out


def _load_yaml_mappings(path: Path) -> tuple[dict, str | None]:
    """读 spec_verifiers.yaml，返回 (mappings, 错误信息)。

    这里必须严格：YAML 语法错误或 `mappings` 不是字典（例如被写成
    字符串、或 `mappings:` 后面为空），都当作**配置损坏**报错退出，
    不能静默当作「0 条映射 → 全部 UNMAPPED → PASS」。
    后者是很危险的假阳性：文件写坏了反而绿灯。

    实测踩过：用 heredoc 写 `mappings: {}` 时把换行写成了字面 `/n`，
    整行被当成一个键，mappings 解析为 None，脚本当时静默 PASS。
    """
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        return {}, f"YAML 解析失败: {exc}"
    if not isinstance(data, dict):
        return {}, f"顶层不是字典，而是 {type(data).__name__}"
    mappings = data.get("mappings")
    if mappings is None:
        return {}, "缺少 `mappings` 键（或值为空），无法判定是否存在映射"
    if not isinstance(mappings, dict):
        return {}, f"`mappings` 应为字典，实际是 {type(mappings).__name__}"
    return mappings, None


def run_specs() -> int:
    print("── 需求级映射：openspec/specs ──")
    if not SPEC_VERIFIERS.is_file():
        print(f"✗ 找不到 {SPEC_VERIFIERS.relative_to(REPO)}")
        return 1
    mappings, err = _load_yaml_mappings(SPEC_VERIFIERS)
    if err:
        print(f"✗ {SPEC_VERIFIERS.relative_to(REPO)} 配置损坏：{err}")
        print("  注意：损坏不等于「0 条映射」，本脚本按失败处理。")
        return 1

    reqs = parse_requirements()
    print(f"基线 Requirement 共 {len(reqs)} 条；已登记映射 {len(mappings)} 条")
    print()

    counts = {"MAPPED": 0, "NO_MACHINE": 0, "BROKEN": 0, "UNMAPPED": 0}
    broken: list[tuple[str, str]] = []
    unmapped: list[str] = []
    no_machine: list[tuple[str, str]] = []

    for cap, title in reqs:
        key = f"{cap}#{title}"
        check = mappings.get(key)
        if not check:
            counts["UNMAPPED"] += 1
            unmapped.append(key)
            continue
        ok, detail = eval_check(check if isinstance(check, dict) else {})
        if not ok:
            counts["BROKEN"] += 1
            broken.append((key, detail))
        elif isinstance(check, dict) and check.get("check") in ("no_machine_check", "manual"):
            # ⚠️ 关键：显式无验证的条目**不并入 MAPPED**。
            # 并进去会让「40 有验证 + 21 无验证」显示成「61 已映射」，
            # 指标立刻变成自我安慰——这正是本次变更要修的病。
            # `manual` 也归到这一类：它是旧写法，语义与 no_machine_check 相同
            # （有归属、无判据），只是少了 reason 与 owner 两个字段。
            counts["NO_MACHINE"] += 1
            no_machine.append((key, detail))
        else:
            counts["MAPPED"] += 1

    print(f"  {'MAPPED':<9} {counts['MAPPED']:>3} 条  （有机械判据且当前成立）")
    print(f"  {'no_chk':<9} {counts['NO_MACHINE']:>3} 条  （显式声明无机械验证，见下）")
    for state in ("BROKEN", "UNMAPPED"):
        print(f"  {state:<9} {counts[state]:>3} 条")
        if state == "BROKEN":
            for key, why in broken:
                print(f"        {key} → {why}")

    if no_machine:
        print()
        print("  显式无机械验证明细（有归属、有理由，不计入 MAPPED）：")
        for key, detail in no_machine:
            print(f"        {key}（{detail}）")

    if unmapped and len(unmapped) <= 8:
        print()
        print("  未映射明细：")
        for key in unmapped:
            print(f"        {key}")

    extra = sorted(set(mappings) - {f"{c}#{t}" for c, t in reqs})
    if extra:
        print()
        print(f"  ⚠ 映射键在基线中找不到（键已过期）: {', '.join(extra)}")

    print()
    total = sum(counts.values())
    print(
        f"  合计 {total} 条 = MAPPED {counts['MAPPED']} + "
        f"no_machine_check {counts['NO_MACHINE']} + "
        f"UNMAPPED {counts['UNMAPPED']}（BROKEN {counts['BROKEN']} 不计入）"
    )
    if total != len(reqs):
        # 分母对不上说明 parse_requirements 与映射键之间有一边错位，
        # 这时候任何一个百分比都不可信——直接判失败，别让它静默漂移。
        print(f"  ✗ 计数与基线条数不符：{total} != {len(reqs)}")
        return 1

    print()
    if counts["BROKEN"]:
        print(f"[check_evidence] FAIL：{counts['BROKEN']} 条 BROKEN")
        return 1
    print(
        f"[check_evidence] PASS（无 BROKEN；"
        f"MAPPED {counts['MAPPED']} / no_machine_check {counts['NO_MACHINE']} / "
        f"UNMAPPED {counts['UNMAPPED']} 条待补齐）"
    )
    return 0


# ─────────────────────────── 入口 ───────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="统一证据校验：任务打勾是否属实 / 需求是否有验证映射"
    )
    parser.add_argument("--change", metavar="ID", help="校验某个在途变更的任务证据")
    parser.add_argument("--specs", action="store_true", help="校验基线的需求映射")
    args = parser.parse_args(argv)

    if not args.change and not args.specs:
        parser.print_help()
        return 2

    rc = 0
    if args.change:
        rc |= run_change(args.change)
        if args.specs:
            print()
    if args.specs:
        rc |= run_specs()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
