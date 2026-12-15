"""known_fail 用例必须带原因与日期。

要证明的事：给一条用例标 `known_fail: true`（= 不计入准确率），
必须同时记录**为什么**和**从什么时候起**。否则隔离就退化成"眼不见为净" ——
一条被静默排除的用例，和一条已经不跑的用例没有区别。

两条用例各守一侧：
- `test_known_fail_requires_reason_and_since`：内容——标了就得写原因
- `test_all_eval_files_scanned`：范围——三个用例文件都必须被扫到

第二条存在的理由：`glob('eval/cases*.yaml')` 是个**静默的空匹配**。
将来有人重命名用例文件，glob 匹配不到，第一条测试会「0 条用例、0 个问题」
直接变绿——守卫失效却没有任何信号。所以先断言扫到的文件数。
"""

import glob
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "eval"

# known_fail: true 时必须同时存在的字段
REQUIRED_FIELDS = ("known_fail_reason", "known_fail_since", "known_fail_review_by")

# 到期检查依赖这个格式：字符串比较等价于日期比较只在补零的 YYYY-MM-DD 下成立
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _eval_files() -> list[Path]:
    """eval/cases*.yaml —— cases.yaml / cases-hard.yaml / cases_chain.yaml。"""
    return sorted(Path(p) for p in glob.glob(str(EVAL_DIR / "cases*.yaml")))


def _load_cases(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    # 用例文件都是顶层列表；结构不对时让它直接炸，而不是静默跳过
    assert isinstance(data, list), f"{path.name} 顶层不是列表"
    return data


def test_all_eval_files_scanned():
    """glob 的静默空匹配会让主测试假绿，所以这里先钉住文件数。"""
    files = _eval_files()
    names = [p.name for p in files]
    assert len(files) >= 3, (
        f"只扫到 {len(files)} 个用例文件：{names}。"
        f"预期至少 3 个（cases.yaml / cases-hard.yaml / cases_chain.yaml）。"
        f"若用例文件被重命名，请同步改本测试的 glob——"
        f"否则主测试会「0 条用例」直接变绿。"
    )
    # 三个已知文件逐个点名，避免"凑够了 3 个但其中一个是新加的空文件"
    for expected in ("cases.yaml", "cases-hard.yaml", "cases_chain.yaml"):
        assert expected in names, f"缺少用例文件 {expected}（实际扫到 {names}）"


def test_known_fail_requires_reason_and_since():
    """凡 known_fail: true 的用例，reason 与 since 都必须非空。"""
    problems: list[str] = []
    files = _eval_files()
    assert files, "没有扫到任何 eval/cases*.yaml"

    flagged = 0
    for path in files:
        for case in _load_cases(path):
            if not case.get("known_fail"):
                continue
            flagged += 1
            cid = case.get("id", "<无 id>")
            for field in REQUIRED_FIELDS:
                value = case.get(field)
                # 非空判定：None、空字符串、纯空白都算缺
                if value is None or not str(value).strip():
                    problems.append(f"{path.name}:{cid}:缺 {field}")

    assert not problems, (
        f"以下 known_fail 用例缺少原因或日期（共 {flagged} 条 known_fail 用例）：\n  "
        + "\n  ".join(problems)
        + "\n\n标 known_fail 等于把它从准确率里摘出去，必须写清 why 与 when，"
        "否则隔离就变成静默删除。"
    )


def test_review_by_format():
    """`known_fail_review_by` 必须是 YYYY-MM-DD。

    为什么单独一条：到期检查是 `rb < today` 的**字符串比较**，
    只在补零的 YYYY-MM-DD 下等价于日期比较。写成 "2027-3-15" 时
    `"2027-3-15" < "2027-03-15"` 为 False（'3' > '0'），
    到期永远不触发，且没有任何报错——静默失效。
    """
    problems: list[str] = []
    files = _eval_files()
    assert files, "没有扫到任何 eval/cases*.yaml"

    for path in files:
        for case in _load_cases(path):
            if not case.get("known_fail"):
                continue
            cid = case.get("id", "<无 id>")
            raw = case.get("known_fail_review_by")
            text = "" if raw is None else str(raw).strip()
            # 空值由 test_known_fail_requires_reason_and_since 报，这里只查格式
            if text and not _DATE_RE.match(text):
                problems.append(f"{path.name}:{cid}:known_fail_review_by={text!r}")

    assert not problems, (
        "以下 known_fail 用例的 known_fail_review_by 不是 YYYY-MM-DD 格式：\n  "
        + "\n  ".join(problems)
        + "\n\n到期检查用字符串比较（rb < today），只在补零的 YYYY-MM-DD 下成立。"
        "写成 2027-3-15 这类形式会让到期永远不触发，且无声无息。"
    )


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
