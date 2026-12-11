"""只读契约探针：七条，一次跑完，任一失败 exit 1

1. gitignore 误伤：data-lx-agent/app 下的 .py 被 .gitignore 吃掉 → 代码不会进版本库
2. 向量点数一致：Qdrant 集合点数 == meta 元数据行数
3. L0 条款映射：每份基线的 [L0] 小节都要有登记在案的验证器
4. 合并留痕：每个归档能力变更都能在其 changelog 里找到记录
5. tasks 完成度：在途变更的 tasks.md 须用复选框且全部勾选
6. proposal 格式：在途变更的 proposal.md 须含 `## Why` 与 `## What Changes`
7. 文档数字一致：AGENTS.md / README.md 的关键数字 == 代码与目录真值

只读：不写任何文件。
运行：cd data-lx-agent && uv run python scripts/check_contracts.py
"""

import asyncio
import re
import subprocess
import sys
from pathlib import Path

import requests
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.conf.app_config import app_config  # noqa: E402

REPO = ROOT.parent
SPECS_DIR = REPO / "openspec" / "specs"
CHANGES_DIR = REPO / "openspec" / "changes"
ARCHIVE_DIR = REPO / "openspec" / "changes" / "archive"

# L0 条款 → 验证器映射（键：<能力>#<标题片段>，宽松匹配：标题含片段即命中）
L0_MAP = {
    "sql-security#四道防线": "eval C07 + 单测",
    "sse-protocol#核心字段": "eval 全量 + 前端解析",
    "query-api#鉴权契约": "待实现（M1）",
    "conversation-storage#归属契约": "待实现（M1）",
    "org-scope-auth#行级": "待实现（M1）",
    "retrieval-contract#三路缺一不可": "eval C04 + 停 ES 人工验证（L2）",
    "metric-governance#唯一来源": "check_meta_yaml（停用指标不入向量库）",
    "metric-governance#口径变更流程": "版本递增 + 变更评审（L2）",
    "metric-governance#口径正确性的证明": "eval 13 条复算 + 三轮对照",
    "retrieval-contract#变更规则": "变更提案 + 评审（L2）",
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


def probe_l0() -> tuple[bool, int, list[str]]:
    """探针③：每份基线的 [L0] 小节是否都有登记的验证器。"""
    headings: list[tuple[str, str]] = []
    for spec in sorted(SPECS_DIR.glob("*/spec.md")):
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


def probe_merge_trace() -> tuple[bool, int, list[str]]:
    """探针④：归档变更涉及的能力，在其 changelog 中是否有记录。

    能力 delta 既可能是目录 specs/<cap>/，也可能是文件 specs/<cap>.md；
    只保留 openspec/specs/<cap>/ 确实存在的能力，早期任务规格（t1-…、s1-…）跳过。
    """
    trace: dict[str, set[str]] = {}
    for change_dir in sorted(ARCHIVE_DIR.iterdir()):
        specs_dir = change_dir / "specs"
        if not specs_dir.is_dir():
            continue
        caps = set()
        for entry in specs_dir.iterdir():
            if entry.is_dir() and (SPECS_DIR / entry.name).is_dir():
                caps.add(entry.name)
            elif entry.suffix == ".md" and (SPECS_DIR / entry.stem).is_dir():
                caps.add(entry.stem)
        if caps:
            trace[change_dir.name] = caps

    missing = []
    for change, caps in trace.items():
        # 归档目录名带日期前缀（2026-12-11-foo），changelog 里记的是变更名（foo）。
        # 表里已有「日期」列，名字再带一次日期没有意义，故比对前剥前缀。
        # 报错仍打印原始目录名，便于定位。
        name = change
        m = re.match(r"^\d{4}-\d{2}-\d{2}-(.+)$", change)
        if m:
            name = m.group(1)
        for cap in sorted(caps):
            changelog = SPECS_DIR / cap / "changelog.md"
            content = changelog.read_text(encoding="utf-8") if changelog.exists() else ""
            if name not in content:
                missing.append(f"{change} → {cap}")
    return (not missing), len(trace), missing


def probe_tasks() -> tuple[bool, int, list[str]]:
    """探针⑤：在途变更的 tasks.md 是否用复选框且全部完成。"""
    problems = []
    total = 0
    for change_dir in sorted(CHANGES_DIR.iterdir()):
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
        unchecked = sum(1 for line in boxes if re.match(r"^[-*] \[ \]", line))
        if unchecked:
            problems.append(f"{change_dir.name}/tasks.md 有 {unchecked} 项未完成")
    return (not problems), total, problems


def probe_proposal() -> tuple[bool, int, list[str]]:
    """探针⑥：在途变更的 proposal.md 是否含 `## Why` 与 `## What Changes`。"""
    problems = []
    total = 0
    for change_dir in sorted(CHANGES_DIR.iterdir()):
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


def _count_add_node() -> int:
    """graph.py 里 add_node 的调用次数。"""
    graph_py = ROOT / "app" / "agent" / "graph.py"
    return len(re.findall(r"\badd_node\(", graph_py.read_text(encoding="utf-8")))


def _count_eval_cases() -> int:
    """eval/cases_chain.yaml 的用例条数（`- id:` 行数）。"""
    cases = ROOT / "eval" / "cases_chain.yaml"
    return len(
        re.findall(r"^- id:", cases.read_text(encoding="utf-8"), flags=re.MULTILINE)
    )


def _count_probes() -> int:
    """本文件里 probe_ 开头的探针函数个数。"""
    me = Path(__file__).resolve()
    return len(re.findall(r"^def probe_", me.read_text(encoding="utf-8"), flags=re.MULTILINE))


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


def probe_doc_facts() -> tuple[bool, int, list[str]]:
    """探针⑦：AGENTS.md / README.md 的关键数字是否与真值一致。

    每组数字的正则必须恰好命中 1 处：命中 0 处说明句式被改，
    命中多处说明重复表述，两者都按失败处理（无法判定该信哪个）。
    """
    n_nodes = _count_add_node()
    n_cases = _count_eval_cases()
    n_specs = len([p for p in SPECS_DIR.iterdir() if p.is_dir()])
    n_changes = len([p for p in ARCHIVE_DIR.iterdir() if p.is_dir()])
    n_probes = _count_probes()

    checks = [
        ("AGENTS.md", "节点数", r"(\d+) 个节点", n_nodes),
        ("AGENTS.md", "护栏数", r"(\d+) 条护栏", n_cases),
        ("AGENTS.md", "基线数", r"(\d+) 份基线", n_specs),
        ("AGENTS.md", "变更数", r"(\d+) 个变更", n_changes),
        ("AGENTS.md", "探针条数", r"check_contracts\.py[ \t]*([0-9一二三四五六七八九十]+)[ \t]*条", n_probes),
        ("README.md", "节点数", r"LangGraph（(\d+) 节点）", n_nodes),
        ("README.md", "护栏用例数", r"(\d+) 条护栏用例", n_cases),
    ]

    problems = []
    for rel_path, label, pattern, expect in checks:
        text = (REPO / rel_path).read_text(encoding="utf-8")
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


def main() -> int:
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
        ok, total, unregistered = probe_l0()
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
        ok, total, missing = probe_merge_trace()
        if ok:
            print(f"[4/7] 合并留痕            ... OK（{total} 个归档变更均有记录）")
        else:
            failed = True
            print("[4/7] 合并留痕            ... FAIL")
            for item in missing:
                print(f"       - {item}")
        print("       （仅检测「有 delta 文件但未留痕」；delta 缺失后手工并入的情形无法自动检测）")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[4/7] 合并留痕            ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑤
    try:
        ok, total, problems = probe_tasks()
        if ok:
            print(f"[5/7] tasks 完成度        ... OK（{total} 个在途变更均已完成）")
        else:
            failed = True
            print("[5/7] tasks 完成度        ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[5/7] tasks 完成度        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑥
    try:
        ok, total, problems = probe_proposal()
        if ok:
            print(f"[6/7] proposal 格式       ... OK（{total} 个在途变更均合规）")
        else:
            failed = True
            print("[6/7] proposal 格式       ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[6/7] proposal 格式       ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑦
    try:
        ok, total, problems = probe_doc_facts()
        if ok:
            print(f"[7/7] 文档数字一致        ... OK（{total} 组数字与真值一致）")
        else:
            failed = True
            print("[7/7] 文档数字一致        ... FAIL")
            for item in problems:
                print(f"       - {item}")
        print("       （仅校验上述七组数字；文档的文字描述不在校验范围，仍靠人工）")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[7/7] 文档数字一致        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    print(f"[check_contracts] {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
