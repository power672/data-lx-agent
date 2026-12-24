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
    "manual",
    "no_machine_check",
}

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


def eval_pytest_collects(check: dict) -> tuple[bool, str]:
    """只收集不执行：确认目标文件/目录里有可收集的测试。"""
    path = check.get("path")
    if not path:
        return False, "缺少 path"
    p = _resolve(path)
    if not p.exists():
        return False, f"不存在: {path}"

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
        return False, "收集到 0 个测试"
    return True, f"收集到 {m.group(1)} 个测试"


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
