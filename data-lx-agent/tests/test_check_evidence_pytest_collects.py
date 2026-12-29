"""`check_evidence.py` 的 `pytest_collects` 判据：min_tests / node_ids 两个可选字段。

为什么这几条测试要单独存在：

`check_evidence.py` 是**判据判据的工具**——它错了，所有「已登记映射」的绿都不作数。
而它在本次变更之前没有任何测试（`tests/` 下 grep `check_evidence` 零命中）。
本次给它加了两个可选字段，最容易犯的错是**兼容性**：
不填字段的老条目（18 条 `pytest_collects` 里 6 条独占文件、以及所有 `file_contains`）
必须逐字不变，否则一次「加功能」会顺手改掉 67 条映射的判定语义。

import 方式说明：本文件**不** `import check_evidence`。
`scripts/` 不是包（无 `__init__.py`），而把它加进 `sys.path` 再 import 会与
`app/` 的模块名空间纠缠。用 `importlib` 按文件路径加载，模块级代码只有
`ROOT` 计算与 `app_config` 导入，无副作用。
"""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "data-lx-agent" / "scripts" / "check_evidence.py"

# 用于验证的既有测试文件：19 个收集项（9 个 def test_，参数化展开后 19）
SQL_GUARD = "data-lx-agent/tests/test_sql_guard.py"
SQL_GUARD_COUNT = 19


@pytest.fixture(scope="module")
def ce():
    """按文件路径加载 check_evidence 模块（scripts/ 不是包）。"""
    assert SCRIPT.is_file(), f"找不到 {SCRIPT}"
    spec = importlib.util.spec_from_file_location("check_evidence_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ─────────────── 一、兼容性：不填新字段时行为逐字不变 ───────────────


def test_without_new_fields_behaviour_is_verbatim_unchanged(ce):
    """老条目（不填 min_tests / node_ids）的返回值必须与改动前逐字一致。

    ⚠️ 断言的是**完整元组**，不是 `ok is True`。
    只断言 ok 会把「消息从『收集到 19 个测试』变成『收集到 19 个测试（≥ …）』」
    这种无害漂移放过去——但这类漂移会改掉 `check_evidence --specs` 的
    屏幕上文字，而探针⑥ 与多处文档里都引用了那些字样。
    """
    ok, detail = ce.eval_pytest_collects({"check": "pytest_collects", "path": SQL_GUARD})
    assert (ok, detail) == (True, f"收集到 {SQL_GUARD_COUNT} 个测试")


def test_explicit_none_is_same_as_absent(ce):
    """显式写 `min_tests: null` / `node_ids: null` 与不写等价（YAML 空值很常见）。"""
    ok, detail = ce.eval_pytest_collects(
        {
            "check": "pytest_collects",
            "path": SQL_GUARD,
            "min_tests": None,
            "node_ids": None,
        }
    )
    assert (ok, detail) == (True, f"收集到 {SQL_GUARD_COUNT} 个测试")


# ─────────────── 二、min_tests：治「不锁条数」 ───────────────


def test_min_tests_at_exact_count_passes(ce):
    """边界是「≥」不是「>」：等于实际条数必须 PASS。"""
    ok, detail = ce.eval_pytest_collects(
        {"check": "pytest_collects", "path": SQL_GUARD, "min_tests": SQL_GUARD_COUNT}
    )
    assert ok is True
    assert f"min_tests={SQL_GUARD_COUNT}" in detail


def test_min_tests_one_more_than_actual_is_broken(ce):
    """比实际大 1 → BROKEN，且消息要说清差几条（否则读者看不出是「刚好差一条」）。"""
    ok, detail = ce.eval_pytest_collects(
        {
            "check": "pytest_collects",
            "path": SQL_GUARD,
            "min_tests": SQL_GUARD_COUNT + 1,
        }
    )
    assert ok is False
    assert "少于 min_tests" in detail
    assert "差了 1 条" in detail


def test_min_tests_rejects_non_integer(ce):
    """类型写错要报配置错，不能当成「没填」静默降级成老行为。

    ⚠️ 特别覆盖 `True`：bool 是 int 的子类，`min_tests: true` 会被当成 1，
    一个手滑就把「至少 N 条」变成「至少 1 条」——比不填还危险。
    """
    for bad in ("abc", 1.5, True, [1]):
        ok, detail = ce.eval_pytest_collects(
            {"check": "pytest_collects", "path": SQL_GUARD, "min_tests": bad}
        )
        assert ok is False, f"min_tests={bad!r} 应判配置错"
        assert "min_tests 应为整数" in detail


# ─────────────── 三、node_ids：治「不锁哪一条」 ───────────────


def test_node_ids_all_hit(ce):
    """note 里点名的测试函数都在 → PASS，消息带命中数。"""
    wanted = [
        "test_ensure_limit_appends_for_detail",
        "test_ensure_limit_keeps_pure_aggregate",
        "test_ensure_limit_appends_for_group_by",
    ]
    ok, detail = ce.eval_pytest_collects(
        {"check": "pytest_collects", "path": SQL_GUARD, "node_ids": wanted}
    )
    assert ok is True
    assert f"node_ids {len(wanted)}/{len(wanted)} 命中" in detail


def test_node_ids_missing_one_is_broken_with_name_and_count(ce):
    """缺一条 → BROKEN，消息必须同时给出**缺的名字**与**文件收集到几项**。

    这两个信息缺一不可：只给名字，读者不知道是「名字写错」还是「测试被删」；
    只给条数，读者得自己去翻文件找哪条没了。
    """
    ok, detail = ce.eval_pytest_collects(
        {
            "check": "pytest_collects",
            "path": SQL_GUARD,
            "node_ids": ["test_ensure_limit_appends_for_detail", "test_limit_applied"],
        }
    )
    assert ok is False
    assert "test_limit_applied 未在收集结果中找到" in detail
    assert f"该文件收集到 {SQL_GUARD_COUNT} 项" in detail


def test_node_ids_accepts_parametrize_expansion(ce):
    """**parametrize 展开必须算命中**——这是本变更最容易漏的一条。

    `test_rejects` 在收集结果里是 5 行 `...::test_rejects[SELECT 1; DROP ...]`，
    没有任何一行是光秃秃的 `::test_rejects`。如果匹配写成「逐字相等」，
    那么 note 里点名 `test_rejects` 的映射会全部假 BROKEN，
    而它们恰恰是这个仓库里最该被点名的几条（sql-security 的四个 Scenario）。
    """
    ok, detail = ce.eval_pytest_collects(
        {"check": "pytest_collects", "path": SQL_GUARD, "node_ids": ["test_rejects"]}
    )
    assert ok is True, detail
    assert "1/1 命中" in detail


def test_node_ids_accepts_path_qualified_form(ce):
    """`tests/test_x.py::test_a` 形式也能命中，且 path 段允许是仓库相对路径的后缀。"""
    for spec in (
        f"tests/test_sql_guard.py::test_rejects",
        f"{SQL_GUARD}::test_rejects",
        f"./{SQL_GUARD}::test_rejects",
    ):
        ok, detail = ce.eval_pytest_collects(
            {"check": "pytest_collects", "path": SQL_GUARD, "node_ids": [spec]}
        )
        assert ok is True, f"{spec}: {detail}"


def test_node_ids_path_segment_mismatch_is_broken(ce):
    """path 段指向别的文件 → BROKEN。否则「填了 path 却指错文件」会被静默接受。"""
    ok, detail = ce.eval_pytest_collects(
        {
            "check": "pytest_collects",
            "path": SQL_GUARD,
            "node_ids": ["tests/test_auth.py::test_rejects"],
        }
    )
    assert ok is False
    assert "path 段与 check 的 path 不一致" in detail


def test_node_ids_rejects_bad_type(ce):
    """`node_ids` 必须是字符串列表；写成一个裸字符串会把 13 个字当成 13 个节点。"""
    for bad in ("test_a", ["", "  "], [1, 2]):
        ok, detail = ce.eval_pytest_collects(
            {"check": "pytest_collects", "path": SQL_GUARD, "node_ids": bad}
        )
        assert ok is False, f"node_ids={bad!r} 应判配置错"
        assert "node_ids 应为非空字符串列表" in detail


# ─────────────── 四、组合与纯函数 ───────────────


def test_both_fields_together(ce):
    """两个字段同时给：都必须成立；node_ids 的消息优先（它更精确）。"""
    ok, detail = ce.eval_pytest_collects(
        {
            "check": "pytest_collects",
            "path": SQL_GUARD,
            "min_tests": SQL_GUARD_COUNT,
            "node_ids": ["test_rejects"],
        }
    )
    assert ok is True
    assert "node_ids 1/1 命中" in detail


def test_node_matches_rules(ce):
    """纯函数的三种形态：普通 / parametrize 展开（含空参） / 类方法。"""
    assert ce._node_matches("tests/x.py::test_a", "test_a") is True
    assert ce._node_matches("tests/x.py::test_a[1]", "test_a") is True
    assert ce._node_matches("tests/x.py::test_a[]", "test_a") is True
    assert ce._node_matches("tests/x.py::TestK::test_a[1]", "test_a") is True
    assert ce._node_matches("tests/x.py::test_ab", "test_a") is False


def test_parse_collected_nodes_skips_noise(ce):
    """解析要跳过分隔线、空行、汇总行——否则汇总行会被当成一个节点。"""
    out = "\n".join(
        [
            "============================= test session starts =============================",
            "tests/x.py::test_a",
            "tests/x.py::test_b[1]",
            "",
            "2 tests collected in 0.03s",
        ]
    )
    assert ce._parse_collected_nodes(out) == [
        "tests/x.py::test_a",
        "tests/x.py::test_b[1]",
    ]
