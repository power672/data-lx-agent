"""能力报告的三个核心断言（eval-contract#能力报告，spec.md:376）

补这三条的原因：`eval-contract#能力报告` 2026-12-29 建了 Requirement，
四个 Scenario 里三个**零测试**（删掉报告里 `pass^k` 那一行，当时 387 条全绿），
只能登记 `no_machine_check`，理由写在 `roadmap/11:212`。本文件补上：

  ① 两个口径都打印 —— `pass@k` 与 `pass^k` 两行必须同时出现，各带分子分母，
     且 known_fail 不进分母。**反证**：删掉 `pass^k` 那行 print → 本组必红。
  ② `pass^k ≤ pass@k` —— 多组构造（单轮全过 / 2/3 通过 / 0 通过 /
     含 partial 与 full）都断言分子不等式。**反证**：把 caret 的分子
     从 `all(round_marks)` 改成 `sum(round_marks) >= need`（多数投票）→ 必红。
  ③ subset 不报门禁结论 —— `--only` / `--limit` 下打印 `[GATE] SKIP (subset)`，
     且不得出现 `[GATE] PASS` / `[GATE] FAIL`。**反证**：让 subset 分支
     继续调用 `_evaluate_gate` → 必红。

⚠️ ② 断言的是**分子**（`pass_caret_k <= pass_at_k`，两个整数），不是比率。
   2026-12-29 起两个口径的分母**不再是同一个数**（pass^k 剔除未测），
   比率在这样的两点分布下可以倒挂（A 全过 + B 多数投票挂 = caret 1/1 100%，
   at_k 1/2 50%）——那是分母不同的正常结果，不是统计错误。所以
   「恒成立」只对**分子**成立（caret 通过集合是 at_k 通过集合的子集：
   每轮全过 ⇒ 必然多数投票通过）。

不要在本文件里 import app.*：只取 `eval/run_eval.py` 的纯函数，
与 `tests/test_llm_node_timeouts.py` / `tests/test_gate_split.py` 同一手法。
"""

import importlib.util
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "run_eval_capability_mod", ROOT / "eval" / "run_eval.py")
_re = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_re)

_print_capability_report = _re._print_capability_report


# ── 构造 ──────────────────────────────────────────────────────────────────


def _mk(cid, marks, degs=None, passed=None, known_fail=False):
    """按 `_aggregate` 的输出形状造一条记录。

    passed: True/False/None。None = 全轮降级（「未测」的 full 类）。
    """
    n = len(marks)
    degs = degs or [None] * n
    if passed is None:
        # 全轮降级 → 未测；调用方要显式给 passed=None 才置 None
        pass
    return {
        "id": cid, "passed": passed, "round_marks": marks,
        "round_details": ["d"] * n, "round_degraded": degs,
        "flaky": False, "known_fail": known_fail, "category": "chain",
        "question": f"q-{cid}", "judge": "exact",
        # _print_report 末尾算耗时分布要读这个键
        "elapsed": 1.0, "expected": 1, "actual": 1, "sql": None,
        "detail": "d", "n_pass": sum(1 for m in marks if m), "runs": n,
    }


def _out(capsys, records, runs=3):
    _print_capability_report(records, runs=runs)
    return capsys.readouterr().out


def _nums(out, runs=3):
    """从报告里抠出 (pass@k 分子, 分母, pass^k 分子, 分母)。"""
    import re
    a = re.search(rf"pass@{runs} = (\d+)/(\d+)", out)
    c = re.search(rf"pass\^{runs} = (\d+)/(\d+)", out)
    assert a, f"报告里没有 pass@{runs} 这一行：{out}"
    assert c, f"报告里没有 pass^{runs} 这一行：{out}"
    return (int(a.group(1)), int(a.group(2)),
            int(c.group(1)), int(c.group(2)))


# ── ① 两个口径都打印 ─────────────────────────────────────────────────────


def test_both_pass_at_k_and_pass_caret_k_are_printed(capsys):
    """**断言 ①**：`pass@k` 与 `pass^k` 两行必须同时出现，且各带分子分母。

    构造里故意放一条 known_fail：它不该进任一分子/分母（契约：分母是
    非 known_fail 用例数）。所以两条线都应是 2 条有效用例的分母（3 轮，
    2 条有效 + 1 条 known_fail → 分母 2，不是 3）。

    **反证**：删掉 `_print_capability_report` 里
        print(f'[REPORT] pass^{runs} = ...')
    这一行，本测试立刻红（`_nums` 找不到 pass^3）。
    """
    records = [
        _mk("C01", [True, True, True], passed=True),
        _mk("C02", [True, False, True], passed=True),   # 2/3 多数投票过，非全过
        _mk("C99", [True, True, True], passed=True, known_fail=True),
    ]
    out = _out(capsys, records, runs=3)
    at_k, at_d, caret, caret_d = _nums(out, runs=3)

    assert at_k == 2 and at_d == 2, f"known_fail 不该进 pass@3 分母：{out}"
    assert caret == 1 and caret_d == 2, (
        f"pass^3 应只有 C01 全过（C02 是 2/3）：{out}")
    # 每个 Scenario 的措辞：两行各带分子分母
    assert "pass@3 = 2/2" in out and "pass^3 = 1/2" in out, out
    # 即使 pass^k 很低也要照打（这里故意不构造全 0，全 0 由 ② 的组覆盖）


def test_pass_caret_zero_is_still_printed(capsys):
    """**断言 ① 的边界**：`pass^k = 0` 也必须打印该行，不得省略。

    契约原文：「即使 `pass^k = 0` 也必须打印该行，不得省略、不得折叠为
    「全部 flaky」」。这里构造三条都只有 2/3 → pass^3 = 0/3。

    **反证**：在 `_print_capability_report` 里加 `if pass_caret_k:` 把
    0 跳过 → 本测试红。
    """
    records = [_mk(f"C0{i}", [True, True, False], passed=True) for i in (1, 2, 3)]
    out = _out(capsys, records, runs=3)
    assert "pass^3 = 0/3" in out, f"pass^3=0 也必须打印：{out}"
    assert "pass@3 = 3/3" in out, out
    # 零值也带警告行（多轮且 0 全过）
    assert "契约要求「每轮全过」" in out, out


# ── ② pass^k ≤ pass@k 恒成立 ─────────────────────────────────────────────


# 四组构造：单轮全过 / 2/3 通过 / 0 通过 / 含 partial 与 full。
# 每组的期望值写成元组 (at_k, at_d, caret, caret_d) —— 断言「不等式」的同时
# 断言「数本身对不对」，否则全 0 也能让不等式恒真（那就是永远绿的测试）。
_GROUPS = {
    # runs=1：单轮全过 → 两个口径同值
    "single_run_all_pass": (
        1, [_mk("C01", [True], passed=True)], (1, 1, 1, 1)),
    # runs=3：2/3 通过（多数投票过、非全过）
    "two_of_three": (
        3, [_mk("C01", [True, True, False], passed=True),
            _mk("C02", [True, True, True], passed=True),
            _mk("C03", [False, False, False], passed=False)],
        (2, 3, 1, 3)),
    # runs=3：0 通过
    "none_pass": (
        3, [_mk("C01", [False, False, False], passed=False),
            _mk("C02", [False, False, False], passed=False)],
        (0, 2, 0, 2)),
    # runs=3：含 partial（r2 降级）+ full（全轮降级）
    #   C01 全过 → 两口径都计
    #   C02 [T,T,T] 但 r2 降级 → partial：pass@3 计入（通过）、pass^3 剔除
    #   C03 全轮降级 → full：两口径都剔除
    "partial_and_full": (
        3, [_mk("C01", [True, True, True], passed=True),
            _mk("C02", [True, True, True], degs=[None, None, "filter_table_timeout"],
                passed=True),
            _mk("C03", [True, True, True], degs=["x", "x", "x"], passed=None)],
        (2, 2, 1, 1)),
}


@pytest.mark.parametrize("name", sorted(_GROUPS))
def test_pass_caret_k_never_exceeds_pass_at_k(capsys, name):
    """**断言 ②**：`pass^k ≤ pass@k` 恒成立（分子），四组构造各验一次。

    恒成立的理由：`caret_judged ⊆ judged`（未测在 pass^k 被剔除），
    且「每轮全过 ⇒ 多数投票通过」——所以 caret 的通过集合是 at_k 的函数
    通过集合的子集，分子必然 ≤。

    **反证**：把 caret 分子从
        `sum(1 for r in caret_judged if all(r['round_marks']))`
    改成 `sum(1 for r in caret_judged if sum(r['round_marks']) >= need)`
    （即按多数投票算）→ `two_of_three` 组 caret 从 1 变 2（> at_k 的 2？相等），
    实际 `two_of_three` 的编号看下面断言：caret 期望 1，改后变 2 → 红。
    另一条注入：把 caret 分组从 `not any(round_degraded)` 改成不剔除 →
    `partial_and_full` 组 caret 分母从 1 变 2 → 红。
    """
    runs, records, (exp_at, exp_at_d, exp_caret, exp_caret_d) = _GROUPS[name]
    out = _out(capsys, records, runs=runs)
    at_k, at_d, caret, caret_d = _nums(out, runs=runs)

    assert caret <= at_k, f"{name}: pass^{runs}={caret} > pass@{runs}={at_k}"
    assert (at_k, at_d, caret, caret_d) == (exp_at, exp_at_d, exp_caret, exp_caret_d), (
        f"{name}: 期望 {(exp_at, exp_at_d, exp_caret, exp_caret_d)}，"
        f"实际 {(at_k, at_d, caret, caret_d)}\n{out}")


# ── ③ subset 不报门禁结论 ─────────────────────────────────────────────────


def _run_main(monkeypatch, argv, capsys, tmp_path):
    """跑 `main()` 但把真实评测换成假的，只走「打印 + 门禁分支」。

    `RESULTS_DIR` 必须重定向：`_print_report` 末尾会把 JSON 落到
    `eval/results/<time>.json`，不拦就会在仓库里生成几份假记录
    （2026-12-30 第一次跑时真的生成了 3 份，已清理）。
    """
    monkeypatch.setattr(_re, "_check_known_fail_overdue", lambda *a, **k: None)
    monkeypatch.setattr(_re, "RESULTS_DIR", tmp_path)

    async def _fake_run_eval(**kw):
        return [_mk("C01", [True], passed=True), _mk("C02", [True], passed=True)]

    monkeypatch.setattr(_re, "run_eval", _fake_run_eval)
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as ei:
        _re.main()
    return ei.value.code, capsys.readouterr().out


def test_subset_run_skips_gate_and_reports_no_conclusion(monkeypatch, capsys, tmp_path):
    """**断言 ③**：`--only` / `--limit` 下打印 `[GATE] SKIP (subset)`，
    且**不得**出现 `[GATE] PASS` 或 `[GATE] FAIL`。

    子集运行不能套用全量门禁：门禁的判据是「全集上安全红线/质量回退」，
    在 2 条子集上「都通过」不等于全量通过。

    **反证**：去掉 `main()` 里
        if args.only or args.limit: print('[GATE] SKIP (subset)'); sys.exit(0)
    这个分支，让 --only 继续调 `_evaluate_gate` → `[GATE] PASS` 会出现，
    且 `[GATE] SKIP (subset)` 不会出现 → 本测试红（两条断言都断）。
    """
    code, out = _run_main(monkeypatch, ["run_eval.py", "--only", "C01"], capsys, tmp_path)
    assert code == 0, f"subset 应退出码 0，实际 {code}\n{out}"
    assert "[GATE] SKIP (subset)" in out, f"缺 subset 标记：\n{out}"
    assert "[GATE] PASS" not in out, f"subset 不该报门禁结论（PASS）：\n{out}"
    assert "[GATE] FAIL" not in out, f"subset 不该报门禁结论（FAIL）：\n{out}"


def test_limit_also_skips_gate(monkeypatch, capsys, tmp_path):
    """**断言 ③ 的第二路径**：`--limit`（不是只有 `--only`）同样走 skip。

    只测 `--only` 会漏掉「只给 `--limit` 没给 `--only`」时变红。
    """
    code, out = _run_main(monkeypatch, ["run_eval.py", "--limit", "2"], capsys, tmp_path)
    assert code == 0, f"limit 子集应退出码 0，实际 {code}\n{out}"
    assert "[GATE] SKIP (subset)" in out, out
    assert "[GATE] PASS" not in out and "[GATE] FAIL" not in out, out


def test_full_run_does_report_gate_conclusion(monkeypatch, capsys, tmp_path):
    """**断言 ③ 的对照组**：不传 --only/--limit 时**必须**报门禁结论。

    没有这条，「subset 不报门禁」可以被「永远不报门禁」满足——
    那等于把门禁删了也全绿。
    """
    code, out = _run_main(monkeypatch, ["run_eval.py"], capsys, tmp_path)
    assert "[GATE] SKIP" not in out, f"全量不该 SKIP：\n{out}"
    assert "[GATE] PASS" in out or "[GATE] FAIL" in out, (
        f"全量应报门禁结论：\n{out}")
    assert code in (0, 1, 2), f"退出码应为 0/1/2，实际 {code}\n{out}"
