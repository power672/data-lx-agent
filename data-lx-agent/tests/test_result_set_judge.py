"""`result_set` 判据的 8 条测试（含正负对照）。

要证明的事：明细类查询能用「整个结果集」比对通过，且该拒的仍然拒。
背景：`rows` 判据把维度列的值当字典 key（`run_eval.py:253`），隐含假设
「有一个唯一的非数值列能标识每一行」。明细类没有这种列——C31 三轮 0/3，
其中 r2 的结果集与 gold 逐行完全相同仍被判 FAIL。本判据绕开单列 key，
直接比整个结果集。

正对照（①②③）证明「该过的能过」，负对照（④⑤⑥⑦⑧）证明「不该过的不放水」。
缺任一侧，判据都可能以「恒真」或「恒假」的方式静默坏掉。
"""

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# run_eval.py 不在包内，按路径加载（与 tests/test_canon.py 同一手法）
_spec = importlib.util.spec_from_file_location("run_eval_mod", ROOT / "eval" / "run_eval.py")
run_eval_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval_mod)

_judge_result_set = run_eval_mod._judge_result_set


# ---------- ① 完全相同 → PASS ----------

def test_identical_rows_pass():
    """基准正对照：两边逐行逐列一致。"""
    expected = [
        (Decimal('147.44'), '订单A'),
        (Decimal('143.95'), '订单B'),
    ]
    actual = [
        {'金额': Decimal('147.44'), '订单号': '订单A'},
        {'金额': Decimal('143.95'), '订单号': '订单B'},
    ]
    passed, detail = _judge_result_set(expected, actual)
    assert passed, detail
    assert '2 行完全匹配' in detail


# ---------- ② 行序打乱 → PASS（多重集） ----------

def test_row_order_ignored():
    """行序无关：SQL 没写 ORDER BY 或写反了，只要集合相同就算对。"""
    expected = [
        (Decimal('147.44'), '订单A'),
        (Decimal('143.95'), '订单B'),
        (Decimal('135.54'), '订单C'),
    ]
    actual = [
        {'金额': Decimal('135.54'), '订单号': '订单C'},
        {'金额': Decimal('147.44'), '订单号': '订单A'},
        {'金额': Decimal('143.95'), '订单号': '订单B'},
    ]
    passed, detail = _judge_result_set(expected, actual)
    assert passed, detail


# ---------- ③ 列名不同 → PASS（忽略列名，按位置） ----------

def test_column_names_ignored():
    """gold 用中文别名、模型用英文列名，值一致就算对。

    这条同时钉住 `_canon` 的「保留 dict 结构」：_judge 在调用本判据前
    会先过 _canon（逐值递归但保留 dict），若哪天被改成重建 dict 打乱顺序，
    tuple(r.values()) 的位置对齐就会错位，本用例会 FAIL。
    """
    expected = [
        (Decimal('147.44'), '202611280006500020'),
        (Decimal('143.95'), '202611280006500494'),
    ]
    actual = [
        {'amount': Decimal('147.44'), 'order_id': '202611280006500020'},
        {'amount': Decimal('143.95'), 'order_id': '202611280006500494'},
    ]
    passed, detail = _judge_result_set(expected, actual)
    assert passed, detail


# ---------- ④ 列数不同 → FAIL ----------

def test_column_count_mismatch_fails():
    """多一列少一列都算错：2 列 vs 4 列。"""
    expected = [
        (Decimal('147.44'), '订单A'),
        (Decimal('143.95'), '订单B'),
    ]
    actual = [
        {'a': Decimal('147.44'), 'b': '订单A', 'c': '多余', 'd': '多余'},
        {'a': Decimal('143.95'), 'b': '订单B', 'c': '多余', 'd': '多余'},
    ]
    passed, detail = _judge_result_set(expected, actual)
    assert not passed
    assert '列数不同' in detail
    assert '期望 2 实际 4' in detail


# ---------- ⑤ 某值超容差 → FAIL ----------

def test_value_beyond_tolerance_fails():
    """147.44 vs 147.50 差 0.06 > 0.01 容差，必须拒绝。"""
    expected = [(Decimal('147.44'), '订单A')]
    actual = [{'a': Decimal('147.50'), 'b': '订单A'}]
    passed, detail = _judge_result_set(expected, actual)
    assert not passed, detail
    assert '缺少 1 行' in detail
    assert '多出 1 行' in detail


def test_value_within_tolerance_passes():
    """反向对照：容差内的微小差异（147.44 vs 147.445）不判错。

    没有这一条，⑤ 可能因为「实现里根本没做 round」而碰巧通过，
    容差就等于没实现。
    """
    expected = [(Decimal('147.44'), '订单A')]
    actual = [{'a': Decimal('147.445'), 'b': '订单A'}]
    passed, detail = _judge_result_set(expected, actual)
    assert passed, detail


# ---------- ⑥ 少一行 → FAIL ----------

def test_missing_row_fails():
    """20 行只回 19 行，detail 必须指出「缺少」。"""
    expected = [
        (Decimal('147.44'), '订单A'),
        (Decimal('143.95'), '订单B'),
        (Decimal('135.54'), '订单C'),
    ]
    actual = [
        {'a': Decimal('147.44'), 'b': '订单A'},
        {'a': Decimal('143.95'), 'b': '订单B'},
    ]
    passed, detail = _judge_result_set(expected, actual)
    assert not passed
    assert '缺少 1 行' in detail
    assert '期望 3 行，实际 2 行' in detail


# ---------- ⑦ 重复行 → FAIL（多重集计数） ----------

def test_duplicate_row_counted():
    """expected 有 2 行相同，actual 只 1 行 → FAIL。

    证明用的是多重集（Counter）而不是集合（set）：用 set 的话
    重复行会被去重成 1 条，这条用例就会误判为 PASS。
    """
    expected = [
        (Decimal('50.00'), '同值行'),
        (Decimal('50.00'), '同值行'),
    ]
    actual = [{'a': Decimal('50.00'), 'b': '同值行'}]
    passed, detail = _judge_result_set(expected, actual)
    assert not passed
    assert '缺少 1 行' in detail


# ---------- ⑧ 空 actual → FAIL ----------

def test_empty_actual_fails():
    """模型返回零行 → FAIL（明细查询回到空是错的，应走 empty 判据）。"""
    expected = [(Decimal('147.44'), '订单A')]
    passed, detail = _judge_result_set(expected, [])
    assert not passed
    assert '实际结果为空' in detail


def test_single_dict_actual_accepted():
    """兜底：actual 是单行 dict（非 list）时也要能判，不抛 TypeError。"""
    expected = [(Decimal('147.44'), '订单A')]
    passed, detail = _judge_result_set(expected, {'a': Decimal('147.44'), 'b': '订单A'})
    assert passed, detail


# ---------- ⑪ 数值列的字符串值被强制转数值 → PASS ----------

def test_numeric_string_coerced():
    """gold 该列是数值（Decimal），actual 给了字符串 '147.44' → 应 PASS。

    这是「按列类型归一」的正向证据：不同驱动对同一数值列可能返回
    Decimal、float 或 str，判据不能因为容器类型不同就判错。
    """
    expected = [(Decimal('147.44'),)]
    actual = [{'金额': '147.44'}]
    passed, detail = _judge_result_set(expected, actual)
    assert passed, detail


# ---------- ⑫ 非数值列 18 位数字串不被转 float → PASS ----------

def test_id_string_not_coerced():
    """非数值列的 18 位数字串不被转 float —— gold 与 actual 值相同即 PASS。

    这条是 ⑫ 的基础版（正向）：证明 str 列按字符串也能正常比对成功，
    而且金额列（数值）照样享受 Decimal 归一。
    「不会被转成 float」这件事的**判别性证明**在
    `test_two_distinct_ids_do_not_collide` 里——那条用两个真会碰撞的 id
    证明错误实现会 FAIL 不掉。
    """
    oid = '202611280006500020'
    expected = [(oid, Decimal('147.44'))]
    actual = [{'单号': oid, '金额': Decimal('147.44')}]
    passed, detail = _judge_result_set(expected, actual)
    assert passed, detail

    # 说明性断言：18 位 id 一旦转 float 精度就丢了，正因如此它不能被当数值列
    assert str(int(float(oid))) != oid, (
        '202611280006500020 转 float 后精度已丢——正因如此它不能被当数值列'
    )


def test_two_distinct_ids_do_not_collide():
    """两个只差末一位的单号，转 float 后会撞成同一个值 → 必须仍判 FAIL。

    **这条是判别性测试：正确实现 FAIL，错误实现（按值长相归一）会 PASS。**
    实测：202611280006500020 与 ...021 的 float 值完全相同
    （都是 2.0261128000650003e+17），字符串却不同。

    用例方向：gold 要 id_a，模型给了 id_b。两者是不同订单，答案就是错的。
      · 正确实现（按列类型）：id 列是 str → 字符串比 → '...020' != '...021'
        → 缺少 1 行 / 多出 1 行 → FAIL ✓
      · 错误实现（按值长相）：两者 float 相同 → 两行相等 → PASS ✗
    所以 `assert not passed` 能把错误实现钉死。
    """
    id_a = '202611280006500020'
    id_b = '202611280006500021'
    assert float(id_a) == float(id_b), '前提：这两个 id 转 float 后确实相等'
    assert id_a != id_b, '前提：字符串层面它们是不同的单号'

    expected = [(id_a, Decimal('1.00'))]
    actual = [{'单号': id_b, '金额': Decimal('1.00')}]
    passed, detail = _judge_result_set(expected, actual)
    assert not passed, (
        '两个不同单号被判成同一行——说明 id 列被当数值列做了 float 归一'
    )
    assert '缺少 1 行' in detail and '多出 1 行' in detail


def test_nonnumeric_in_numeric_col_is_readable_fail():
    """该是数值的列给了「abc」→ 可读的 FAIL，不是抛异常。

    canon_row 里 catch (TypeError, ValueError) 并塞哨兵元组，
    就是为了让这种情况变成 detail 里的「缺少/多出」，而不是崩溃。
    """
    expected = [(Decimal('147.44'), '订单A')]
    actual = [{'金额': 'abc', '单号': '订单A'}]
    passed, detail = _judge_result_set(expected, actual)
    assert not passed
    assert '缺少 1 行' in detail or '多出 1 行' in detail
