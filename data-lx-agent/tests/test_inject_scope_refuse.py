"""REFUSE 哨兵穿透测试（inject_scope，2026-12-17）

要防的事：generate_sql 按 prompt 规则主动拒绝时输出字符串 "REFUSE"，
而 REFUSE 的兜底写在 validate_sql——它排在 inject_scope **之后**。
inject_scope 若把 "REFUSE" 当 SQL 解析，会找不到任何事实表，
报出「无法定位需注入的门店维度表」，把正确的拒绝文案盖成技术错误。

为什么此前没暴露：4 条 refused 用例走的是 guard_intent / resolve_org /
filter_metric / execute_sql，**没有一条走 generate_sql 的 REFUSE**。
这条兜底从上线起就没被验证过。

三条的分工：
- ① 基本穿透：REFUSE 原样返回，不置 fatal_error
- ② 大小写与空白：模型输出未必是干净的大写（`refuse`、前后空格都要放行）
- ③ 顺序锁：store_ids 为空时也必须先判 REFUSE

**实测修正**：把哨兵挪到 `if not store_ids` 之后，三条**全红**，不是只有 ③。
因为 ①② 的 state 里根本没有 `store_ids` 键（取出来是 None，同样 falsy），
所以顺序一错，三条都会撞上「未解析辖域」。③ 的独特价值不是"唯一能发现顺序错的"，
而是**唯一显式声明了「store_ids 为空时该报哪个原因」这个判据的那条**——
①② 只是碰巧也依赖它。这个区别值得写清，否则日后有人看到三点全红会以为测试冗余。
"""

import asyncio

from app.agent.nodes.inject_scope import inject_scope


class _Runtime:
    stream_writer = staticmethod(lambda _x: None)


def _run(state: dict) -> dict:
    return asyncio.run(inject_scope(state, _Runtime()))


def test_refuse_sentinel_passes_through():
    """① REFUSE 原样放行，交给 validate_sql 的兜底，不在此处报错。"""
    result = _run({"sql": "REFUSE"})

    assert result == {"sql": "REFUSE"}
    assert "fatal_error" not in result
    assert "rejected_reason" not in result


def test_refuse_case_insensitive_and_whitespace():
    """② 大小写与前后空白不影响判定（与 validate_sql 的判据保持一致）。"""
    result = _run({"sql": "  refuse  "})

    assert result == {"sql": "  refuse  "}
    assert "fatal_error" not in result


def test_refuse_wins_over_missing_store_ids():
    """③ store_ids 显式为空时，「模型主动拒绝」优先于「未解析辖域」。

    这条是本文件里唯一**显式**声明该判据的用例：它把 `store_ids: []` 写进
    state，从而明确表达「即便辖域为空，REFUSE 也是更准确的原因」。

    ① ② 的 state 没有 `store_ids` 键（取出来是 None，同样 falsy），
    所以哨兵一旦挪到 `if not store_ids` 之后，三条会一起变红——
    实测如此。③ 的价值不是"唯一能发现顺序错的"，而是"唯一把这条判据说出来的"。
    """
    result = _run({"sql": "REFUSE", "store_ids": []})

    assert result == {"sql": "REFUSE"}
    assert "fatal_error" not in result
    assert "rejected_reason" not in result
