"""只读契约探针：六条，一次跑完，任一失败 exit 1

1. gitignore 误伤：data-lx-agent/app 下的 .py 被 .gitignore 吃掉 → 代码不会进版本库
2. 向量点数一致：Qdrant 集合点数 == meta 元数据行数
3. L0 条款映射：每份基线的 [L0] 小节都要有登记在案的验证器
4. tasks 完成度：在途变更的 tasks.md 须用复选框且全部勾选
5. proposal 格式：在途变更的 proposal.md 须含 `## Why` 与 `## What Changes`
6. 文档数字一致：AGENTS.md / README.md 的关键数字 == 代码与目录真值

只读：不写任何文件。
运行：cd data-lx-agent && uv run python scripts/check_contracts.py
"""

import argparse
import asyncio
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

import requests
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.conf.app_config import app_config  # noqa: E402

REPO = ROOT.parent

# L0 条款 → 验证器映射（键：<能力>#<标题片段>，宽松匹配：标题含片段即命中）
# 注意：本表的值是**人写的说明**，probe_l0 只校验键是否登记，
# 不校验值是否属实。2026-12-14 已发生一次：归属契约实现后
# 本表仍写「待实现（M1）」。结构性修法见 roadmap/11 待升级项「状态表」。
L0_MAP = {
    "sql-security#四道防线": "eval C07 + 单测",
    "sse-protocol#核心字段": "eval 全量 + 前端解析",
    "query-api#鉴权契约": "单测 test_auth(7) + 越权用例 C14/C15/C16",
    "conversation-storage#归属契约": "单测 test_owner_scope(14) + test_route_auth(3) + 404 语义实测",
    "org-scope-auth#行级": "13 条护栏 + 越权 C14/C16 + 注入后 EXPLAIN",
    "retrieval-contract#三路缺一不可": "eval C04 + 停 ES 人工验证（L2）",
    "metric-governance#唯一来源": "check_meta_yaml（停用指标不入向量库）",
    "metric-governance#口径变更流程": "版本递增 + 变更评审（L2）",
    "metric-governance#口径正确性的证明": "eval 口径类用例复算 + 三轮对照",
    "retrieval-contract#变更规则": "变更提案 + 评审（L2）",
    "sse-protocol#终止帧不变式": "单测 test_silent_termination(3) + eval 全量",
}


def _db_count(sql: str) -> int:
    """在 meta 库上取单值计数。"""

    async def _run() -> int:
        cfg = app_config.db_meta
        url = (
            f"mysql+asyncmy://{cfg.user}:{cfg.password}"
            f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
        )
        engine = create_async_engine(url, pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql))
                return int(result.scalar_one())
        finally:
            await engine.dispose()

    return asyncio.run(_run())


def _qdrant_points(collection: str) -> int:
    cfg = app_config.qdrant
    url = f"http://{cfg.host}:{cfg.port}/collections/{collection}"
    resp = requests.get(url, timeout=5)
    resp.raise_for_status()
    return int(resp.json()["result"]["points_count"])


def probe_gitignore() -> tuple[bool, list[str]]:
    """探针①：app 下的 .py 是否被 .gitignore 误伤。"""
    files = sorted(
        p.relative_to(REPO).as_posix() for p in (ROOT / "app").rglob("*.py")
    )
    proc = subprocess.run(
        ["git", "-C", str(REPO), "check-ignore", "--stdin"],
        input="\n".join(files),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    ignored = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return (not ignored), ignored


def probe_points() -> tuple[bool, str, list[str]]:
    """探针②：Qdrant 点数与 meta 行数是否一致。"""
    col_actual = _qdrant_points("data-lx-agent-column")
    col_expect = _db_count("SELECT COUNT(*) FROM meta.column_info")
    met_actual = _qdrant_points("data-lx-agent-metric")
    met_expect = _db_count("SELECT COUNT(*) FROM meta.metric_info WHERE enabled = 1")

    detail = f"column {col_actual}/{col_expect}, metric {met_actual}/{met_expect}"
    problems = []
    if col_actual != col_expect:
        problems.append(f"column 实际 {col_actual} ≠ 期望 {col_expect}")
    if met_actual != met_expect:
        problems.append(f"metric 实际 {met_actual} ≠ 期望 {met_expect}")
    return (not problems), detail, problems


def probe_l0(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针③：每份基线的 [L0] 小节是否都有登记的验证器。"""
    root = root if root is not None else ROOT
    specs = root.parent / "openspec" / "specs"
    headings: list[tuple[str, str]] = []
    for spec in sorted(specs.glob("*/spec.md")):
        cap = spec.parent.name
        for line in spec.read_text(encoding="utf-8").splitlines():
            if not line.startswith(("## ", "### ")) or "[L0]" not in line:
                continue
            title = line.lstrip("#").strip()
            headings.append((cap, title))

    unregistered = []
    for cap, title in headings:
        hit = any(
            key.split("#", 1)[0] == cap and key.split("#", 1)[1] in title
            for key in L0_MAP
        )
        if not hit:
            unregistered.append(f"{cap}: {title}")
    return (not unregistered), len(headings), unregistered


def probe_tasks(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针④：在途变更的 tasks.md 是否用复选框且全部完成。

    与探针⑦的职责划分：变更有 `tasks.evidence.yaml` 时，勾选是否属实
    由 ⑦ 判定（它会同时看「勾没勾」与「证据成立不成立」），④ 不再数未勾项，
    只确认复选框格式仍在——否则同一件「没做完」会被两条探针重复报一次。
    """
    root = root if root is not None else ROOT
    changes = root.parent / "openspec" / "changes"
    problems = []
    total = 0
    delegated = 0
    for change_dir in sorted(changes.iterdir()):
        if not change_dir.is_dir() or change_dir.name == "archive":
            continue
        tasks = change_dir / "tasks.md"
        if not tasks.is_file():
            continue
        total += 1
        text = tasks.read_text(encoding="utf-8")
        boxes = [
            line.strip()
            for line in text.splitlines()
            if re.match(r"^\s*[-*] \[", line)
        ]
        if not boxes:
            problems.append(
                f"{change_dir.name}/tasks.md 无复选框，openspec archive 不会校验完成度"
            )
            continue
        # 有证据文件 → 完成度交由 ⑦ 判定，这里只管格式
        if (change_dir / "tasks.evidence.yaml").is_file():
            delegated += 1
            continue
        unchecked = sum(1 for line in boxes if re.match(r"^[-*] \[ \]", line))
        if unchecked:
            problems.append(f"{change_dir.name}/tasks.md 有 {unchecked} 项未完成")
    return (not problems), total, problems, delegated


def probe_evidence(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针⑦：在途变更的任务证据是否属实；基线需求映射是否断裂。

    实现方式：**subprocess 调 check_evidence.py**，而非 import 其函数。

    选 subprocess 的理由：
    - check_evidence 会 `asyncio.run()` 建库引擎；本脚本在探针②里已用
      自己的 asyncio.run() 跑过数据库查询，同进程内再嵌套容易踩事件循环
    - 它与本脚本是两个独立工具，通过 exit code 契约解耦，任一方内部重构
      不影响另一方；import 会把两者的模块级副作用（sys.path、配置加载）缠在一起
    - 代价是慢一点（多一次解释器启动，约 0.3s），对每轮一次的探针可接受

    与探针④的分工：④ 在发现 `tasks.evidence.yaml` 时直接跳过该变更
    （报「由 ⑦ 接管」），避免「没做完」被两条探针重复报。
    """
    root = root if root is not None else ROOT
    changes = root.parent / "openspec" / "changes"
    script = root / "scripts" / "check_evidence.py"
    problems: list[str] = []
    scope_count = 0

    if not script.is_file():
        return False, 0, [f"找不到 {script.relative_to(root.parent).as_posix()}"]

    def _run(args: list[str]) -> tuple[bool, str]:
        # 判据 15 两端都要设：encoding= 管父进程解码，env 里的
        # PYTHONIOENCODING 管子进程编码。被调方 check_evidence.py 的输出
        # 含中文（「PASS（无 BROKEN；UNMAPPED 68 条待补齐）」），
        # 只设 encoding 等于赌它不写中文。
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run(
            [sys.executable, str(script), *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=180,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, out

    # ── 每个在途变更的任务证据 ──
    for change_dir in sorted(changes.iterdir()):
        if not change_dir.is_dir() or change_dir.name == "archive":
            continue
        if not (change_dir / "tasks.evidence.yaml").is_file():
            continue  # 无证据文件：由探针④ 按未勾项数兜底
        scope_count += 1
        ok, out = _run(["--change", change_dir.name])
        if not ok:
            detail = _summarize_evidence(out)
            problems.append(f"{change_dir.name}/tasks.evidence.yaml {detail}")

    # ── 基线需求映射 ──
    if (root.parent / "openspec" / "spec_verifiers.yaml").is_file():
        scope_count += 1
        ok, out = _run(["--specs"])
        if not ok:
            detail = _summarize_evidence(out)
            problems.append(f"spec_verifiers.yaml {detail}")

    return (not problems), scope_count, problems


def _summarize_evidence(out: str) -> str:
    """从 check_evidence 的输出里摘出有用的一两行，别把整段贴进探针。"""
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    for ln in lines:
        if "FAIL：" in ln:
            return ln.replace("[check_evidence] FAIL：", "")
    for ln in lines:
        if ln.startswith("✗"):
            return ln.lstrip("✗ ")
    return lines[-1] if lines else "无输出"


def probe_proposal(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针⑤：在途变更的 proposal.md 是否含 `## Why` 与 `## What Changes`。"""
    root = root if root is not None else ROOT
    changes = root.parent / "openspec" / "changes"
    problems = []
    total = 0
    for change_dir in sorted(changes.iterdir()):
        if not change_dir.is_dir() or change_dir.name == "archive":
            continue
        proposal = change_dir / "proposal.md"
        if not proposal.is_file():
            continue
        total += 1
        heads = [
            line.strip()
            for line in proposal.read_text(encoding="utf-8").splitlines()
            if line.startswith("## ")
        ]
        if not any(h.startswith("## Why") for h in heads):
            problems.append(f"{change_dir.name}/proposal.md 缺 ## Why")
        if not any(h.startswith("## What Changes") for h in heads):
            problems.append(f"{change_dir.name}/proposal.md 缺 ## What Changes")
    return (not problems), total, problems


def _count_add_node(root: Path) -> int:
    """graph.py 里 add_node 的调用次数。"""
    graph_py = root / "app" / "agent" / "graph.py"
    return len(re.findall(r"\badd_node\(", graph_py.read_text(encoding="utf-8")))


def _count_eval_cases(root: Path) -> int:
    """eval/cases_chain.yaml 的用例条数（`- id:` 行数）。"""
    cases = root / "eval" / "cases_chain.yaml"
    return len(
        re.findall(r"^- id:", cases.read_text(encoding="utf-8"), flags=re.MULTILINE)
    )


def _count_probes() -> int:
    """本文件里 probe_ 开头的探针函数个数。"""
    me = Path(__file__).resolve()
    return len(re.findall(r"^def probe_", me.read_text(encoding="utf-8"), flags=re.MULTILINE))


def _count_tests(root: Path) -> int:
    """跑 `pytest --collect-only -q` 取用例数（「N tests collected」那行）。

    为什么真的去收集而不是数 `def test_`：
    parametrize 会让一个函数展开成多条用例，数函数会少算。收集数是 pytest
    自己的口径，也是「单测 N 条」这句话唯一说得清的真值。

    代价：约 2–3 秒（要 import 整个 app 包）。可接受——这个数字今年漂了
    3 次（14→94→102），再让它免检才是真贵。

    失败处理：返回 -1 而不是抛异常。拿不到真值时，调用方会把「注释里的数字
    ≠ -1」判成 FAIL，而不是静默通过——宁可报错也不假装一致。
    """
    try:
        # 判据 15 两端都要设。这里解码失败的代价比别处更大：下面只捕
        # OSError / SubprocessError，而 UnicodeDecodeError 是 ValueError 的
        # 子类，**接不住**——一旦乱码，探针⑥ 不是返回 -1，而是直接把整个
        # check_contracts 打崩，六条探针一起失声。errors="replace" + env
        # 两层保险：前者保证不抛，后者保证不乱码。
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=180,
        )
    except (OSError, subprocess.SubprocessError):
        return -1
    m = re.search(r"(\d+) tests? collected", proc.stdout)
    return int(m.group(1)) if m else -1


_CN_DIGITS = {
    "零": 0, "一": 1, "二": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}


def _to_int(token: str) -> int:
    """把「7」或「七」这类数字写法统一成 int。"""
    if token.isdigit():
        return int(token)
    if token == "十":
        return 10
    if token.startswith("十"):
        return 10 + _CN_DIGITS[token[1]]
    if token.endswith("十"):
        return _CN_DIGITS[token[0]] * 10
    if "十" in token:
        tens, ones = token.split("十", 1)
        return _CN_DIGITS[tens] * 10 + _CN_DIGITS[ones]
    return _CN_DIGITS[token]


def probe_doc_facts(
    root: Path | None = None, n_tests_override: int | None = None
) -> tuple[bool, int, list[str]]:
    """探针⑥：AGENTS.md / README.md 的关键数字是否与真值一致。

    每组数字的正则必须恰好命中 1 处：命中 0 处说明句式被改，
    命中多处说明重复表述，两者都按失败处理（无法判定该信哪个）。

    n_tests_override：仅供自检注入。自检在临时目录里造假仓库，那里没有可收集
    的测试用例，真跑 pytest 只会得到 0；故由夹具显式声明「单测条数」的真值，
    否则合规样本永远 FAIL。生产路径（override=None）始终真跑 pytest。
    """
    root = root if root is not None else ROOT
    specs = root.parent / "openspec" / "specs"
    changes = root.parent / "openspec" / "changes"
    archive = changes / "archive"
    n_nodes = _count_add_node(root)
    n_cases = _count_eval_cases(root)
    n_specs = len([p for p in specs.iterdir() if p.is_dir()])
    n_changes = len([p for p in archive.iterdir() if p.is_dir()])
    n_probes = _count_probes()
    n_tests = n_tests_override if n_tests_override is not None else _count_tests(root)

    checks = [
        ("AGENTS.md", "节点数", r"(\d+) 个节点", n_nodes),
        ("AGENTS.md", "护栏数", r"(\d+) 条护栏", n_cases),
        ("AGENTS.md", "基线数", r"(\d+) 份基线", n_specs),
        ("AGENTS.md", "变更数", r"(\d+) 个变更", n_changes),
        ("AGENTS.md", "探针条数", r"check_contracts\.py[ \t]*([0-9一二三四五六七八九十]+)[ \t]*条", n_probes),
        # 单测条数：今年已漂 3 次（14→94→102），纳入探针后不再免检。
        # 真值取自 pytest --collect-only（含 parametrize 展开）。
        ("AGENTS.md", "单测条数", r"# 守卫单测（(\d+) 条）", n_tests),
        ("README.md", "节点数", r"LangGraph（(\d+) 节点）", n_nodes),
        ("README.md", "护栏用例数", r"(\d+) 条护栏用例", n_cases),
        # roadmap/README 的数字都锚定到表格行或标题行，避免宽泛匹配多处命中
        ("openspec/roadmap/README.md", "归档变更数", r"## 二、迭代时间线（(\d+) 个归档变更）", n_changes),
        ("openspec/roadmap/README.md", "节点数", r"\| 节点 \| (\d+) 个 \|", n_nodes),
        ("openspec/roadmap/README.md", "护栏数", r"\| 评测 \| (\d+) 条护栏 \d+/\d+ \|", n_cases),
        # roadmap/11 的「最近归档」也写了一遍归档数，此前无守护：
        # 2026-12-14 归档 housekeeping 时它停在 32，两处都改了才对上。
        # 同一真值副本越多，越要一起纳入，否则改漏一处反而更难发现。
        ("openspec/roadmap/11-进度总览.md", "最近归档数", r"共 (\d+) 个。完整时间线见", n_changes),
    ]

    problems = []
    for rel_path, label, pattern, expect in checks:
        if expect < 0:
            # 真值取不到（pytest 收集失败/超时）。不静默放过：这正是
            # 「字段无人解析就会说谎」的场景，宁可报错也不假装一致。
            problems.append(
                f"{rel_path} {label} 真值无法确定（pytest --collect-only 收集失败），"
                f"无法校验注释里的数字是否属实"
            )
            continue
        text = (root.parent / rel_path).read_text(encoding="utf-8")
        hits = re.findall(pattern, text)
        if len(hits) != 1:
            problems.append(
                f"{rel_path} {label} 正则命中 {len(hits)} 处，期望恰好 1 处"
                f"（句式被改或表述重复）"
            )
            continue
        actual = _to_int(hits[0])
        if actual != expect:
            problems.append(f"{rel_path} {label} 期望 {expect} 实际 {actual}")
    return (not problems), len(checks), problems


def _write(path: Path, content: str) -> None:
    """写夹具文件，自动建父目录。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _disp_width(s: str) -> int:
    """按终端显示宽度计字符数（中文/全角算 2）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _pad(s: str, width: int) -> str:
    """左侧对齐到指定显示宽度。"""
    return s + " " * max(1, width - _disp_width(s))


# 自检实际覆盖的探针；新增 probe_xxx 却没写自检时，覆盖率检查会红
SELFTEST_ANCHORS = ("probe_l0", "probe_tasks", "probe_proposal", "probe_doc_facts")

# 自检夹具里「单测条数」的声明值。夹具在临时目录里伪造仓库，那里没有可收集的
# 用例，真跑 pytest 只会得到 0；因此由夹具自己声明真值，经 n_tests_override
# 注入。生产路径始终真跑 pytest --collect-only。
_FIXTURE_N_TESTS = 2

# 依赖真实环境（git 状态、Qdrant、MySQL），无法用临时目录造假
# probe_evidence：以 subprocess 跑 check_evidence.py，其路径解析锚定真实仓库根
# （REPO = scripts/.. 的父级），临时夹具目录下找不到 openspec/specs 与
# spec_verifiers.yaml，无法构造自洽的合规样本；改由探针⑦ 自身的三条
# 阳性对照（LIE / STALE / BROKEN，见 tasks.md 与验证记录）人工覆盖。
SELFTEST_EXCLUDED = {"probe_gitignore", "probe_points", "probe_evidence"}


def run_self_test() -> int:
    """自检：给每条文件类探针注入合规与违规夹具，断言 PASS/FAIL 各就其位。

    ① gitignore 依赖真实 git 状态、② 向量点数依赖 Qdrant 与 MySQL，
    两者无法用临时目录造假，不在自检范围，仍靠人工阳性对照。

    合规夹具**不可从被测数据反推**：若标题取自 L0_MAP 首键，那么改了映射键
    夹具会跟着变，自检与探针同步漂移、永远通过。故锚点写死为真实存在的
    sql-security / 四道防线；一旦映射被改坏，合规样本立刻 FAIL。
    """
    all_probes = {
        name for name, obj in globals().items()
        if name.startswith("probe_") and callable(obj)
    }
    covered = set(SELFTEST_ANCHORS)
    uncovered = sorted(all_probes - covered - SELFTEST_EXCLUDED)

    if uncovered:
        print("[self-test] 覆盖率检查 ... FAIL")
        print(f"       - 以下探针未纳入自检也未声明排除：{'、'.join(uncovered)}")
        print("[check_contracts] SELF-TEST FAIL")
        return 1

    anchor_cap, anchor_title = "sql-security", "四道防线"

    results: list[tuple[str, bool, str]] = []

    def _check(name: str, fn, good_root: Path, bad_root: Path, **kwargs) -> None:
        try:
            good_ok = fn(good_root, **kwargs)[0]
        except Exception as e:  # noqa: BLE001
            results.append((name, False, f"合规样本抛异常：{type(e).__name__}: {e}"))
            return
        try:
            bad_ok = fn(bad_root, **kwargs)[0]
        except Exception as e:  # noqa: BLE001
            results.append((name, False, f"违规样本抛异常：{type(e).__name__}: {e}"))
            return

        if good_ok and not bad_ok:
            results.append((name, True, "合规=PASS 违规=FAIL"))
        elif not good_ok and not bad_ok:
            results.append((name, False, "合规样本没 PASS（夹具或探针失效）"))
        elif good_ok and bad_ok:
            results.append((name, False, "违规样本没 FAIL（探针已死）"))
        else:
            results.append((name, False, "合规未 PASS 且违规未 FAIL（探针反转）"))

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)

        # ---- ③ probe_l0 ----
        # 探针取 root.parent/openspec/specs，故 root 是 repo，openspec 与它同级
        ok_l0 = t / "l0_ok"
        _write(
            ok_l0 / "openspec" / "specs" / anchor_cap / "spec.md",
            f"### Requirement: {anchor_title} [L0]\n",
        )
        (ok_l0 / "repo").mkdir(parents=True, exist_ok=True)
        bad_l0 = t / "l0_bad"
        _write(
            bad_l0 / "openspec" / "specs" / anchor_cap / "spec.md",
            "### Requirement: 自检未知条款 [L0]\n",
        )
        (bad_l0 / "repo").mkdir(parents=True, exist_ok=True)
        _check("③ L0 条款映射", probe_l0, ok_l0 / "repo", bad_l0 / "repo")

        # ---- ④ probe_tasks ----
        ok_tasks = t / "tasks_ok" / "openspec" / "changes" / "foo" / "tasks.md"
        _write(ok_tasks, "# Tasks\n\n- [x] 已完成\n")
        bad_tasks = t / "tasks_bad" / "openspec" / "changes" / "foo" / "tasks.md"
        _write(bad_tasks, "# Tasks\n\n- [ ] 未完成\n")
        (t / "tasks_ok" / "repo").mkdir(parents=True, exist_ok=True)
        (t / "tasks_bad" / "repo").mkdir(parents=True, exist_ok=True)
        _check(
            "④ tasks 完成度",
            probe_tasks,
            t / "tasks_ok" / "repo",
            t / "tasks_bad" / "repo",
        )

        # ---- ④ 的委派分支：有 evidence 文件时，④ 不再数未勾项 ----
        # 夹具刻意做成「有未勾项 + 有 evidence」→ ④ 必须 PASS（让位给 ⑦）。
        # 若这条断言失效（例如 ④ 又去数未勾项），「没做完」会被 ④ 与 ⑦ 重复报。
        delegated = t / "tasks_delegated" / "openspec" / "changes" / "foo"
        _write(delegated / "tasks.md", "# Tasks\n\n- [ ] 未完成但证据由 ⑦ 判\n")
        _write(delegated / "tasks.evidence.yaml", "version: 1\ntasks: {}\n")
        (t / "tasks_delegated" / "repo").mkdir(parents=True, exist_ok=True)
        try:
            ok_d, _, _, n_del = probe_tasks(t / "tasks_delegated" / "repo")
            if ok_d and n_del == 1:
                results.append(("④ 委派给 ⑦", True, "有 evidence 时不再数未勾项"))
            else:
                results.append(
                    ("④ 委派给 ⑦", False, f"应 PASS 且委派 1 个，实际 ok={ok_d} delegated={n_del}")
                )
        except Exception as e:  # noqa: BLE001
            results.append(("④ 委派给 ⑦", False, f"抛异常：{type(e).__name__}: {e}"))

        # ---- ⑤ probe_proposal ----
        ok_prop = t / "prop_ok" / "openspec" / "changes" / "foo" / "proposal.md"
        _write(ok_prop, "# Proposal\n\n## Why\n\n理由。\n\n## What Changes\n\n改动。\n")
        bad_prop = t / "prop_bad" / "openspec" / "changes" / "foo" / "proposal.md"
        _write(bad_prop, "# Proposal\n\n## What Changes\n\n改动。\n")
        (t / "prop_ok" / "repo").mkdir(parents=True, exist_ok=True)
        (t / "prop_bad" / "repo").mkdir(parents=True, exist_ok=True)
        _check(
            "⑤ proposal 格式",
            probe_proposal,
            t / "prop_ok" / "repo",
            t / "prop_bad" / "repo",
        )

        # ---- ⑥ probe_doc_facts ----
        def _build_doc_tree(base: Path, agents_nodes: str) -> Path:
            """真值目录是 base/repo（app/ eval/ 在此），文档与 openspec 在 base。

            与真实布局一致：ROOT=data-lx-agent（app、eval），
            REPO=ROOT.parent（AGENTS.md、README.md、openspec/）。
            """
            repo = base / "repo"
            _write(repo / "app" / "agent" / "graph.py", "a.add_node('x')\nb.add_node('y')\n")
            _write(repo / "eval" / "cases_chain.yaml", "- id: A\n- id: B\n- id: C\n")
            _write(base / "openspec" / "specs" / "cap" / "spec.md", "### Requirement: x [L0]\n")
            (base / "openspec" / "changes" / "archive").mkdir(parents=True, exist_ok=True)
            _write(
                base / "AGENTS.md",
                f"{agents_nodes} 个节点\n3 条护栏\n1 份基线\n0 个变更\n"
                f"scripts/check_contracts.py {_count_probes()} 条\n"
                f"# 守卫单测（{_FIXTURE_N_TESTS} 条）\n",
            )
            _write(base / "README.md", "LangGraph（2 节点）\n3 条护栏用例\n")
            _write(
                base / "openspec" / "roadmap" / "README.md",
                "## 二、迭代时间线（0 个归档变更）\n"
                "| 节点 | 2 个 |\n"
                "| 评测 | 3 条护栏 3/3 |\n",
            )
            # roadmap/11 的「最近归档」：夹具的 archive 目录是空的，真值 0。
            _write(
                base / "openspec" / "roadmap" / "11-进度总览.md",
                "见 `openspec/changes/archive/`，共 0 个。完整时间线见 `README.md` §二。\n",
            )
            return repo

        good_repo = _build_doc_tree(t / "doc_ok", "2")
        bad_repo = _build_doc_tree(t / "doc_bad", "3")
        _check(
            "⑥ 文档数字一致",
            probe_doc_facts,
            good_repo,
            bad_repo,
            n_tests_override=_FIXTURE_N_TESTS,
        )

    failed = False
    for name, ok, detail in results:
        if ok:
            print(f"[self-test] {_pad(name, 30)} {detail}  OK")
        else:
            failed = True
            print(f"[self-test] {_pad(name, 30)} MISMATCH（{detail}）")

    print("（① gitignore 与 ② 向量点数依赖真实环境，不在自检范围，仍靠人工阳性对照）")
    print(
        f"[self-test] 覆盖率检查  已覆盖 {len(covered & all_probes)} 条"
        f" / 排除 {len(SELFTEST_EXCLUDED & all_probes)} 条"
        f" / 未覆盖 {len(uncovered)} 条  OK"
    )
    print(
        "[check_contracts] SELF-TEST "
        + ("FAIL" if failed else "PASS")
    )
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    # argv 由 tools.py 透传；直接运行脚本时回落到 sys.argv[1:]
    parser = argparse.ArgumentParser(
        description="契约探针（七条）+ 自检",
        epilog="示例：check_contracts.py --self-test",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="只跑探针自检（含覆盖率检查）",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    failed = False

    # 探针①
    try:
        ok, ignored = probe_gitignore()
        if ok:
            print("[1/7] gitignore 误伤      ... OK")
        else:
            failed = True
            print("[1/7] gitignore 误伤      ... FAIL")
            for item in ignored:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[1/7] gitignore 误伤      ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针②
    try:
        ok, detail, problems = probe_points()
        if ok:
            print(f"[2/7] 向量点数一致        ... OK（{detail}）")
        else:
            failed = True
            print("[2/7] 向量点数一致        ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[2/7] 向量点数一致        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针③
    try:
        ok, total, unregistered = probe_l0(ROOT)
        if ok:
            print(f"[3/7] L0 条款映射         ... OK（{total} 条已登记）")
        else:
            failed = True
            print("[3/7] L0 条款映射         ... FAIL")
            for item in unregistered:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[3/7] L0 条款映射         ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针④
    try:
        ok, total, problems, delegated = probe_tasks(ROOT)
        if ok:
            extra = f"{delegated} 个由 ⑦ 接管" if delegated else "均已完成"
            print(f"[4/7] tasks 完成度        ... OK（{total} 个在途变更，{extra}）")
        else:
            failed = True
            print("[4/7] tasks 完成度        ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[4/7] tasks 完成度        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑤
    try:
        ok, total, problems = probe_proposal(ROOT)
        if ok:
            print(f"[5/7] proposal 格式       ... OK（{total} 个在途变更均合规）")
        else:
            failed = True
            print("[5/7] proposal 格式       ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[5/7] proposal 格式       ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑥
    try:
        ok, total, problems = probe_doc_facts(ROOT)
        if ok:
            print(f"[6/7] 文档数字一致        ... OK（{total} 组数字与真值一致）")
        else:
            failed = True
            print("[6/7] 文档数字一致        ... FAIL")
            for item in problems:
                print(f"       - {item}")
        print(
            f"       （仅校验上述 {total} 组数字；文档的文字描述不在校验范围，仍靠人工）"
        )
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[6/7] 文档数字一致        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑦
    try:
        ok, total, problems = probe_evidence(ROOT)
        if ok:
            print(f"[7/7] 证据校验            ... OK（{total} 个作用域通过）")
        else:
            failed = True
            print("[7/7] 证据校验            ... FAIL")
            for item in problems:
                print(f"       - {item}")
        print("       （LIE/STALE/BROKEN → FAIL；UNMAPPED 不致命，由 spec-traceability 补齐）")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[7/7] 证据校验            ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    print(f"[check_contracts] {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
