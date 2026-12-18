"""ranking 判据单测（2026-12-18，修 C33 的列定位缺陷）

背景：`_judge` 的 `ranking` 分支原先按**位置**取名称列——
`dim_keys[0]` 是「第一个非数值列」。模型只要多投影一个 id 列，
且它排在名称列之前，就会拿 id 当名称。实测 C33：

    gold:  [('瓜子0670', Decimal('123.45')), ...]
    actual: [{'product_id': 'P00670', 'product_name': '瓜子0670', 'gmv': ...}, ...]

`dim_keys[0]` 取到 `product_id`，于是判成「第 1 名不符: 期望 瓜子0670
实际 P00670」——**结果其实完全正确，是判据看错了列。**

修法：按**列的类型**定位（名称在任一非数值列里命中即可，数值在任一数值列里
命中即可），多给的列忽略。**但行序必须严格一致**——这是 ranking 与 rows
的唯一区别，绝不放宽。

本文件第 ④ 条就是守这条线的负向对照：改判据最容易犯的错，
就是顺手把顺序也放成多重集比较。
"""

import pytest

from eval.run_eval import _judge


def _rows(*dicts):
    """构造模型侧结果（list[dict]，插入顺序即 SQL 投影顺序）。"""
    return list(dicts)


# gold：前 5 名商品及其销售额（list[tuple]，与 gold_sql 的原始行同构）
GOLD = [
    ("瓜子0670", 1234.56),
    ("薯片0301", 987.65),
    ("糖果1188", 876.54),
    ("饼干0042", 765.43),
    ("辣条2001", 654.32),
]


# ── ① 两列标准形态 ────────────────────────────────────────────────────────

def test_two_columns_standard_passes():
    """最朴素的形态：名称 + 数值两列，顺序正确 → PASS。"""
    actual = _rows(
        {"product_name": "瓜子0670", "gmv": 1234.56},
        {"product_name": "薯片0301", "gmv": 987.65},
        {"product_name": "糖果1188", "gmv": 876.54},
        {"product_name": "饼干0042", "gmv": 765.43},
        {"product_name": "辣条2001", "gmv": 654.32},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert passed, detail


# ── ② 三列：多一个 id 列，且在名称列之前（本次 C33 的真实形态）────────────

def test_extra_id_column_before_name_passes():
    """模型多投影 product_id 且排在名称列之前 → 仍须 PASS。

    这是 C33 的实际形态。旧实现 `dim_keys[0]` 会取到 `product_id`，
    把 'P00670' 当成名称跟 gold 的 '瓜子0670' 比，判 FAIL——
    结果完全正确却报错，是最坏的一类假阴性。
    """
    actual = _rows(
        {"product_id": "P00670", "product_name": "瓜子0670", "gmv": 1234.56},
        {"product_id": "P00301", "product_name": "薯片0301", "gmv": 987.65},
        {"product_id": "P01188", "product_name": "糖果1188", "gmv": 876.54},
        {"product_id": "P00042", "product_name": "饼干0042", "gmv": 765.43},
        {"product_id": "P02001", "product_name": "辣条2001", "gmv": 654.32},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert passed, f'多一个 id 列不该判错，实际 detail: {detail}'


# ── ③ 列序颠倒：数值列在前 ────────────────────────────────────────────────

def test_value_column_first_passes():
    """数值列排在名称列之前 → 仍须 PASS（按类型定位，不按位置）。"""
    actual = _rows(
        {"gmv": 1234.56, "product_name": "瓜子0670"},
        {"gmv": 987.65, "product_name": "薯片0301"},
        {"gmv": 876.54, "product_name": "糖果1188"},
        {"gmv": 765.43, "product_name": "饼干0042"},
        {"gmv": 654.32, "product_name": "辣条2001"},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert passed, detail


# ── ④ 顺序错 → FAIL（负向对照：只放宽列定位，不放松顺序）──────────────────

def test_wrong_order_fails():
    """第 1 名与第 2 名互换 → 必须 FAIL。

    **这是本文件最关键的负向对照。** ranking 的语义就是「有序」，
    把它放宽成多重集比较，ranking 就退化成 rows——
    那样第 ② 条能过的原因就变成"反正不比顺序"，而不是"列定位修对了"。
    """
    actual = _rows(
        {"product_name": "薯片0301", "gmv": 987.65},   # ← 应与第 2 行对调
        {"product_name": "瓜子0670", "gmv": 1234.56},
        {"product_name": "糖果1188", "gmv": 876.54},
        {"product_name": "饼干0042", "gmv": 765.43},
        {"product_name": "辣条2001", "gmv": 654.32},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert not passed, "顺序错必须 FAIL——否则 ranking 退化成 rows（多重集比较）"
    assert "第 1 名" in detail, f'应指出第几名错，实际 detail: {detail}'


def test_wrong_order_with_extra_id_column_fails():
    """带 id 列且顺序错 → 仍须 FAIL。

    第 ② 条（多 id 列 → PASS）与第 ④ 条（顺序错 → FAIL）相乘：
    证明"多列"与"顺序"是两个独立维度，修好前者没顺带放过后者。
    """
    actual = _rows(
        {"product_id": "P00301", "product_name": "薯片0301", "gmv": 987.65},
        {"product_id": "P00670", "product_name": "瓜子0670", "gmv": 1234.56},
        {"product_id": "P01188", "product_name": "糖果1188", "gmv": 876.54},
        {"product_id": "P00042", "product_name": "饼干0042", "gmv": 765.43},
        {"product_id": "P02001", "product_name": "辣条2001", "gmv": 654.32},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert not passed, "多列 + 顺序错，仍必须 FAIL"
    assert "第 1 名" in detail, detail


# ── ⑤ 数值超容差 → FAIL ──────────────────────────────────────────────────

def test_value_beyond_tolerance_fails():
    """第 2 名数值差 1.0（远超 0.01 容差）→ FAIL。"""
    actual = _rows(
        {"product_name": "瓜子0670", "gmv": 1234.56},
        {"product_name": "薯片0301", "gmv": 988.65},   # 987.65 + 1.0
        {"product_name": "糖果1188", "gmv": 876.54},
        {"product_name": "饼干0042", "gmv": 765.43},
        {"product_name": "辣条2001", "gmv": 654.32},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert not passed, "数值超容差必须 FAIL"
    assert "数值不符" in detail, detail


# ── 补充：行数不同 → FAIL（列定位放宽不该顺带放宽行数）──────────────────

def test_row_count_mismatch_fails():
    actual = _rows(
        {"product_name": "瓜子0670", "gmv": 1234.56},
        {"product_name": "薯片0301", "gmv": 987.65},
    )
    passed, detail = _judge("ranking", GOLD, actual)
    assert not passed
    assert "行数不同" in detail, detail
