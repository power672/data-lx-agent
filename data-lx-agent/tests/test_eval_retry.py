"""评测失败归因（--retry-fail）的判定逻辑与「默认不改变行为」。

要证明两件事：

1. **三分类判得对**：`_triage_verdict` 用「两次的 SQL 是否相同」「两次的结果是否
   相同」两个布尔量，区分出疑似 A 真回归 / B LLM 随机 / C 环境抖动。判错方向，
   会把排查的人引到错的地方——本来该查数据，却被指去改代码。

2. **不开参数时一次都不多跑**（`test_retry_count_is_controlled_by_param`）。这条是
   **反证**：前三条只证明「重跑时判得对」，不证明「不重跑时一次都不多跑」。少了它，
   「默认 0 不改变现有行为」就只是个声明，没有任何证据；而全量 42 条约 15 分钟，
   多跑一轮就是白等 15 分钟，且会花掉一次 LLM 额度。

为什么不真跑图：
`_triage_verdict` 是纯函数，`run_once` 的副作用只有「调 `_run_case`」和「打印」。
真跑一次 C44 要几十秒且结果取决于模型运气；用桩替换 `_run_case`，调用次数与
返回内容都完全确定，才能把「调了几次」当作断言对象。
"""

import asyncio
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 与 tests/test_aggregate.py 同一取向：run_eval.py 不是包内模块，按路径加载，
# 不 import app.*（只取纯函数与 run_once，避免拖起 DB / LLM 依赖）
_spec = importlib.util.spec_from_file_location("run_eval_mod", ROOT / "eval" / "run_eval.py")
run_eval_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval_mod)

_triage_verdict = run_eval_mod._triage_verdict
_normalize_sql = run_eval_mod._normalize_sql
_triage_line = run_eval_mod._triage_line
run_once = run_eval_mod.run_once

_SQL = "SELECT store_id, SUM(amt) FROM t GROUP BY store_id"


def _rows(*vals):
    """结果集的最小形状：list[dict]（模型输出的实际形态）。"""
    return [{"store_id": f"S{i:05d}", "value": v} for i, v in enumerate(vals)]


# ── ① same：同 SQL 同结果 ──────────────────────────────────────────────────

def test_retry_same_sql_same_result_is_same():
    """两次同 SQL、同结果 → same（疑似 A 真回归）。

    这是最重要的一条：`same` 意味着「稳定地错」，改代码之前先看它，别去查数据。
    顺带钉住空白归一：模型重跑时常在换行/缩进上抖动，若把纯空白差异当成 SQL
    不同，几乎每次重跑都会判成 llm_variance，这个功能就没用了。但大小写与等价
    改写**不**归一——那些是真实差异，见 `_normalize_sql` 的 docstring。
    """
    triage = _triage_verdict(_SQL, _rows(1, 2), _SQL, _rows(1, 2))
    assert triage["sql_same"] is True
    assert triage["result_same"] is True
    assert triage["verdict"] == "same"

    # 只差空白仍算同一条
    assert _normalize_sql("SELECT  a\nFROM   t") == _normalize_sql("SELECT a FROM t")
    assert _normalize_sql(None) == ""
    assert _triage_verdict("SELECT  a\nFROM   t", _rows(1),
                           "SELECT a FROM t", _rows(1))["verdict"] == "same"


# ── ② env：同 SQL 不同结果 ─────────────────────────────────────────────────

def test_retry_same_sql_diff_result_is_env():
    """同 SQL、结果不同 → env（疑似 C 环境/数据抖动）。

    代码没变而结果变了，第一条该查的是数据与连接，不是口径。

    边界一并钉住：**两次都没有结果集 → env，不是 same。**「稳定地错」的前提是
    错得有内容可看；两次都空说明两次都在图/执行层就断了（连接、超时、异常），
    最可能是环境。判 same 会把人往「口径改错」引偏——而口径改错不会让结果集
    整块消失。
    """
    triage = _triage_verdict(_SQL, _rows(1, 2), _SQL, _rows(1, 9))
    assert triage["sql_same"] is True
    assert triage["result_same"] is False
    assert triage["verdict"] == "env"

    empty = _triage_verdict(_SQL, None, _SQL, None)
    assert empty["sql_same"] is True
    assert empty["result_same"] is False
    assert empty["verdict"] == "env"
    assert "没有可比对象" in empty["reason"]


# ── ③ llm_variance：SQL 不同 ───────────────────────────────────────────────

def test_retry_diff_sql_is_llm_variance():
    """SQL 不同 → llm_variance（疑似 B LLM 随机），**结果相同也一样**。

    这两次生成的 SQL 换了个写法却撞出同一份结果，说明模型的选择不稳定。
    不能因为结果一样就判 same —— 那会掩盖「提示词让模型游移」这个真问题。
    """
    triage = _triage_verdict(
        _SQL, _rows(1, 2),
        "SELECT store_id, SUM(amt) FROM sales GROUP BY store_id", _rows(1, 2),
    )
    assert triage["sql_same"] is False
    assert triage["result_same"] is True
    assert triage["verdict"] == "llm_variance"


# ── ④ 反证：重跑次数由参数控制，且不改判定 ─────────────────────────────────

def _case(cid="C99"):
    """`run_once` 只需要这些字段来拼 record。"""
    return {"id": cid, "category": "chain", "question": "合成用例（不跑图）",
            "judge": "exact", "known_fail": False}


def _fail_record():
    """第一次执行：FAIL，有 SQL 有结果（有内容可看）。"""
    return dict(passed=False, detail="结果集不符（合成）", sql=_SQL,
                expected=None, actual=_rows(1, 2), elapsed=0.0)


def _install_counting_stub(monkeypatch, results):
    """把 `_run_case` 换成按序返回 `results` 的计数桩。

    `calls` 是断言对象：它记的是**真的被调了几次**，不是「应该调几次」。
    """
    calls = []
    seq = list(results)

    async def _stub(session, context, case, principals, round_idx=0):
        calls.append(case["id"])
        return seq[len(calls) - 1] if len(calls) <= len(seq) else seq[-1]

    monkeypatch.setattr(run_eval_mod, "_run_case", _stub)
    return calls


def test_retry_count_is_controlled_by_param(monkeypatch):
    """`retry_fail=0` → 只跑一次；`retry_fail=1` → 跑两次，**且都不改判定**。

    前半是「默认不改变现有行为」的**唯一证据**：三条正向测试都只覆盖
    `retry_fail > 0` 的路径，把重跑写成无条件的（比如漏了 `retry_fail > 0`）
    也不会被任何测试发现——而后果是每次评测全量多花一轮时间与额度。

    后半是「重跑只产证据，不改判定」的**唯一证据**：如果重跑通过就改判 PASS，
    这个参数就成了「多跑几次总能过」的后门，门禁直接失效。
    """
    # retry_fail=0：一次都不多跑，也不留归因记录
    calls0 = _install_counting_stub(monkeypatch, [_fail_record()])
    rec0 = asyncio.run(run_once(None, None, [_case()], {}, 0, retry_fail=0))[0]
    assert calls0 == ["C99"], f"retry_fail=0 却调了 {len(calls0)} 次 _run_case"
    assert rec0["passed"] is False
    assert "triage" not in rec0, "retry_fail=0 不应产生归因记录"

    # retry_fail=1：多跑一次；第二次 PASS 也不改判
    second = dict(passed=True, detail="PASS", sql=_SQL,
                  expected=None, actual=_rows(1, 2), elapsed=0.0)
    calls1 = _install_counting_stub(monkeypatch, [_fail_record(), second])
    rec1 = asyncio.run(run_once(None, None, [_case()], {}, 0, retry_fail=1))[0]
    assert calls1 == ["C99", "C99"], f"retry_fail=1 应调 2 次，实际 {len(calls1)} 次"
    assert rec1["passed"] is False, "重跑通过不得改判 PASS"
    assert rec1["triage"]["verdict"] == "same"
    assert rec1["triage"]["retry_passed"] is True
    assert rec1["triage"]["exec_error"] is False, "合成 detail 不含执行错误"
    assert "仍计 FAIL" in _triage_line(rec1["triage"])


def test_retry_exec_error_is_flagged_without_changing_verdict(monkeypatch):
    """第一次超时 → `triage['exec_error']` 为真，但 **verdict 仍是 llm_variance**。

    这条来自全量实测（2026-12-25）的真实教训：
    - `C43` 型：多输出一列（`期望 7 实际 8`），重跑换写法就 6 行全对 → 纯写法抖动。
    - `C30` 型：第一次用 `p.sku` 关联 109s **超时**，重跑改用 `f.product_id` 后 8s
      通过 → SQL 文本确实不同（故仍是 `llm_variance`），但那不同的后果是**性能差
      一个量级**，指向「同一语义的两种写法有一种会超时」这个真问题。

    若不区分，C30 型会被当成「随机、重跑就好」躺在噪声里没人查。所以加一个标记——
    但**只标记、不改判定**，否则就违背了「重跑只提供证据」的原则。
    """
    slow = dict(passed=False, sql=_SQL, expected=None, actual=None, elapsed=109.4,
                detail="执行错误: (3024, 'Query execution was interrupted, "
                       "maximum statement execution time exceeded')")
    fast = dict(passed=True, detail="期望 2.41 实际 2.41（容差 0.01）",
                sql="SELECT SUM(x) FROM y", expected=None, actual=_rows(1), elapsed=0.0)
    _install_counting_stub(monkeypatch, [slow, fast])

    rec = asyncio.run(run_once(None, None, [_case()], {}, 0, retry_fail=1))[0]

    assert rec["triage"]["exec_error"] is True
    assert rec["triage"]["verdict"] == "llm_variance", "两次 SQL 不同，verdict 不变"
    assert rec["passed"] is False, "标记不得升格为改判"
    line = _triage_line(rec["triage"])
    assert "别当纯噪声" in line
    assert "仍计 FAIL" in line
