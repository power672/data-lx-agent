"""validate_sql 的扇出拦截端到端测试（grain-metadata tasks 3.2）

要证明的事：`detect_fanout` 被**真正接进了 validate_sql 节点**，
而不是只作为一个能返回警告的模块存在。

为什么走节点而不是直接调 detect_fanout：
那已经在 tests/test_fanout_guard.py 里测过了。这里要测的是「接入」——
节点在什么位置调它、返回值怎么落到 state 的 error 字段、
合法 SQL 会不会被误拦。直接调 detect_fanout 只能测判定逻辑，
测不出"接了但接错位置"（例如把检查放在 EXPLAIN 之后，
错误就会被 EXPLAIN 的异常抢先返回）。

为什么用假仓储：
真仓储要连 MySQL 且会真执行 EXPLAIN。本文件的断言对象是
「节点在 EXPLAIN 之前拦下扇出」，EXPLAIN 是否成功与它无关。
假仓储的 validate_sql 记下调用次数，用来断言"被拦时没走到 EXPLAIN"。
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent.nodes.validate_sql import validate_sql  # noqa: E402


class _SilentWriter:
    """节点只用 runtime.stream_writer 推 stage 文案；这里吞掉。"""

    def __call__(self, _payload: dict) -> None:
        pass


class _FakeRepo:
    """假 dw 仓储：只实现 validate_sql，并记录被调用次数。

    真实现会连库跑 EXPLAIN。这里只需回答"节点有没有走到 EXPLAIN"。
    """

    def __init__(self) -> None:
        self.calls = 0

    async def validate_sql(self, sql: str) -> None:  # noqa: ARG002 - 签名对齐
        self.calls += 1


class _Runtime:
    """不挂 graph 的最小 runtime：节点需要 context["dw_mysql_repository"]。"""

    def __init__(self, repo: _FakeRepo) -> None:
        self.stream_writer = _SilentWriter()
        self.context = {"dw_mysql_repository": repo}


def _run(sql: str) -> tuple[dict, _FakeRepo]:
    repo = _FakeRepo()
    state = {"sql": sql, "query": "今年销售额多少"}
    result = asyncio.run(validate_sql(state, _Runtime(repo)))
    return result, repo


# C13 的形态：dim_date 是日粒度，month_key 只是属性，按月键 JOIN 会放大。
_BAD_SQL = (
    "SELECT SUM(a.gmv) FROM dw.ads_store_month a "
    "JOIN dw.dim_date d ON a.month_key = d.month_key "
    "WHERE d.year_key = 2026"
)

# C13 的 gold_sql：单表聚合，不 JOIN，不会扇出。
_GOOD_SQL = (
    "SELECT ROUND(SUM(order_amount),2) FROM dw.fact_order "
    "WHERE date_id BETWEEN 20260101 AND 20261209"
)


def test_fanout_sql_is_rejected() -> None:
    """① C13 形态的错误 SQL → error 含「扇出」与「dim_date」。

    同时断言 error 不是 None 而是字符串——节点用 `{"error": ...}` 表达
    "可重试的失败"，若误写成 fatal_error，correct_sql 就不会被触发，
    用户拿到的是死路。
    """
    result, repo = _run(_BAD_SQL)

    assert result.get("error"), f"应返回 error，实际 {result}"
    assert "扇出" in result["error"], f"文案未含「扇出」：{result['error']}"
    assert "dim_date" in result["error"], f"文案未点名 dim_date：{result['error']}"
    # 关键：被拦时不该走到 EXPLAIN——扇出是合法 SQL，EXPLAIN 查不出来，
    # 若走到了说明检查放在了 EXPLAIN 之后。
    assert repo.calls == 0, f"扇出应 EXPLAIN 之前被拦，实际调用了 {repo.calls} 次"


def test_correct_sql_passes() -> None:
    """② 正确 SQL → error 为 None，且 sql 非空。

    正向对照：只有"该拦的拦了、该放的放了"，才能说明拦截依据是扇出风险
    而不是"看见 JOIN 就拦"或"什么都拦"。
    """
    result, repo = _run(_GOOD_SQL)

    assert result.get("error") is None, f"正确 SQL 不应报错，实际 {result.get('error')}"
    assert result.get("sql"), f"应回填 sql，实际 {result}"
    assert repo.calls == 1, f"正确 SQL 应走到 EXPLAIN 一次，实际 {repo.calls} 次"
