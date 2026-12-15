"""多轮聚合的判定逻辑（纯函数，合成轮次）。

要证明的事：`_aggregate` 把 N 轮的逐条结果聚合成「过 / 不过 / flaky」时，
判据确实是「N 轮中 ≥ ceil(N/2) 轮通过」，且 `flaky` 只在**通过了但非每轮都过**
时为真。这两件事是整个门禁的支点——判错方向，门禁要么白严、要么白松。

为什么用合成轮次而不是真跑三轮：
真跑 18 条 × 3 轮约 13 分钟，且能否撞上 flaky 全看模型运气；
`_aggregate` 是纯函数，把轮次直接喂进去，结果是确定的、可复现的。

覆盖的三个边界：
- N=1：`ceil(0.5)=1`，等价于必须全过（没有聚合空间）
- N=2：需要 1 轮通过即可，故「一过一败」是 flaky 而非失败
- N=3：需要 2 轮通过，故「一过两败」才是失败
"""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# run_eval.py 不是包内模块，按路径加载（与 tests/test_claim_args.py 的取向一致：
# 不 import app.*，只取这一个纯函数，避免拖起 DB / LLM 依赖）
_spec = importlib.util.spec_from_file_location("run_eval_mod", ROOT / "eval" / "run_eval.py")
run_eval_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval_mod)

_aggregate = run_eval_mod._aggregate


def _case(cid="C01"):
    """聚合只需要用例的元信息，判分字段由轮次记录提供。"""
    return {
        "id": cid,
        "category": "chain",
        "question": "合成用例",
        "judge": "exact",
        "known_fail": False,
    }


def _rounds(marks: list[bool], cid="C01") -> list[dict]:
    """把 [True, False, ...] 摊成 all_rounds 的形状：每轮一个 {cid: record}。"""
    return [
        {cid: {"passed": m, "detail": "PASS" if m else "FAIL",
               "sql": None, "expected": 1, "actual": 1 if m else 2, "elapsed": 1.0}}
        for m in marks
    ]


def _agg(marks: list[bool]) -> dict:
    merged = _aggregate(_rounds(marks), [_case()])
    assert len(merged) == 1
    return merged[0]


# ---- ① ~ ④：三轮 ----

def test_three_of_three_pass():
    """① 三轮全过 → 通过，不 flaky。"""
    rec = _agg([True, True, True])
    assert rec["passed"] is True
    assert rec["flaky"] is False
    assert rec["n_pass"] == 3
    assert rec["runs"] == 3


def test_two_of_three_pass_is_flaky():
    """② 两过一败 → 通过（≥2），且标 flaky。"""
    rec = _agg([True, False, True])
    assert rec["passed"] is True
    assert rec["flaky"] is True
    assert rec["n_pass"] == 2


def test_one_of_three_pass_fails():
    """③ 一过两败 → 不通过（1 < 2），且不 flaky（flaky 以通过为前提）。"""
    rec = _agg([True, False, False])
    assert rec["passed"] is False
    assert rec["flaky"] is False
    assert rec["n_pass"] == 1


def test_false_true_false_fails():
    """④ 中间轮过、两侧失败 → 仍是不通过，不能因为"有一轮过"就放行。"""
    rec = _agg([False, True, False])
    assert rec["passed"] is False
    assert rec["flaky"] is False
    assert rec["n_pass"] == 1


# ---- ⑤ ~ ⑥：两轮 ----

def test_two_of_two_pass():
    """⑤ 两轮全过 → 通过，不 flaky。"""
    rec = _agg([True, True])
    assert rec["passed"] is True
    assert rec["flaky"] is False
    assert rec["n_pass"] == 2


def test_one_of_two_pass_is_flaky():
    """⑥ 一过一败 → 通过（ceil(2/2)=1），且标 flaky。

    这是 N=2 与 N=3 的语义差别：两轮时只要过 1 轮就算通过，
    所以「一过一败」是 flaky 而不是失败。
    """
    rec = _agg([True, False])
    assert rec["passed"] is True
    assert rec["flaky"] is True
    assert rec["n_pass"] == 1


# ---- ⑦ ~ ⑧：单轮（无聚合空间）----

def test_single_round_pass():
    """⑦ 单轮通过 → 通过，不 flaky（没有"其它轮"可比）。"""
    rec = _agg([True])
    assert rec["passed"] is True
    assert rec["flaky"] is False
    assert rec["runs"] == 1


def test_single_round_fail():
    """⑧ 单轮失败 → 不通过。ceil(1/2)=1，故单轮必须全过。"""
    rec = _agg([False])
    assert rec["passed"] is False
    assert rec["flaky"] is False


def test_round_marks_preserved():
    """每轮明细必须保留：只知道 2/3 无法回溯是哪几轮翻的车。"""
    rec = _agg([True, False, True])
    assert rec["round_marks"] == [True, False, True]
    assert len(rec["round_details"]) == 3


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
