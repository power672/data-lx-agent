"""周环比异常判定与阈值声明的单测（M4 第 4 步）

被测：
  - app/agent/nodes/plan_analysis.py 的 `build_anomaly_sql` / `_period_key_of` /
    `plan_analysis` 的 anomaly 分支
  - app/agent/anomaly_map.py 的 `load_anomaly_thresholds` / `threshold_for`

为什么这些断言值得存在：
异常分支与贡献分支一样**绕过 LLM**——模板错就是确定性地错，没有任何一层会
怀疑它。而它比贡献分支多两个特有的坑：

  ① **阈值必须来自声明，不能来自代码常量**。写死在代码里的阈值用户改不动，
     且改一次要发一次版。测法是「换一份 yaml，生成的 SQL 必须跟着变」，
     而不是「断言 SQL 里有 -15」——后者把测试和配置绑死，配置一改测试就红，
     逼着人把测试改成新的数字，于是测试退化成配置的回声。
  ② **阈值过滤必须是 HAVING**。写成 WHERE 会 1064（MySQL 的 WHERE 在投影
     之前求值，不认列别名）。这是「能不能跑」的问题，不是风格问题。

不启服务、不连库、不调模型：被测函数是纯函数。
"""

import asyncio
import textwrap

import pytest

from app.agent.anomaly_map import (
    AnomalyDeclarationError,
    threshold_for,
)
from app.agent.nodes.plan_analysis import (
    build_anomaly_sql,
    build_contribution_sql,
    plan_analysis,
    _period_key_of,
)


# ==================== 桩 ====================


class _StubWriter:
    def __init__(self):
        self.chunks = []

    def __call__(self, chunk):
        self.chunks.append(chunk)


class _StubRuntime:
    """只提供 stream_writer，plan_analysis 不用其他 context 字段。"""

    def __init__(self):
        self.stream_writer = _StubWriter()


def _state(query, week_key=None, compare_with=None):
    """周粒度 state。字段形状照抄 resolve_time._range()，不多不少。"""
    time_range = None
    if week_key or compare_with:
        time_range = {
            "granularity": "week",
            "week_key": week_key,
            "month_key": None,
            "year_key": None,
            "start": 20261130,
            "end": 20261206,
            "compare_with": compare_with,
        }
    return {"query": query, "time_range": time_range}


def _run(state):
    rt = _StubRuntime()
    out = asyncio.run(plan_analysis(state, rt))
    return out, rt


@pytest.fixture
def swap_threshold(tmp_path, monkeypatch):
    """把 conf/anomaly.yaml 临时换成给定内容，用完自动还原。

    为什么要能换：见模块 docstring ①——断言「SQL 里的阈值跟着配置走」，
    而不是断言「SQL 里有 -15」。后者一改配置就得改测试，测的是数字不是行为。
    """
    from app.agent import anomaly_map

    def _swap(value, operator="≤", min_abs_impact=0):
        p = tmp_path / "anomaly.yaml"
        p.write_text(
            textwrap.dedent(
                f"""
                version: 1
                thresholds:
                  - name: wow_drop
                    metric: wow
                    granularity: week
                    operator: "{operator}"
                    value: {value}
                    basis: 测试用
                    min_abs_impact: {min_abs_impact}
                    owner: test
                    enabled: true
                """
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(anomaly_map, "ANOMALY_PATH", p)
        anomaly_map.load_anomaly_thresholds.cache_clear()
        return p

    yield _swap
    anomaly_map.load_anomaly_thresholds.cache_clear()


# ==================== ① 阈值来自声明，不来自代码 ====================


def test_threshold_comes_from_declaration(swap_threshold):
    """① 换配置 → 生成的 SQL 跟着变。阈值不是代码常量。"""
    swap_threshold(-15)
    sql15 = build_anomaly_sql("门店", "2026-W49", "2026-W48", threshold_for("wow_drop")["value"])
    assert "HAVING 变化率 <= -15" in sql15, sql15

    swap_threshold(-20)
    sql20 = build_anomaly_sql("门店", "2026-W49", "2026-W48", threshold_for("wow_drop")["value"])
    assert "HAVING 变化率 <= -20" in sql20, sql20
    assert "-15" not in sql20.split("HAVING")[1], f"阈值没跟着配置变：\n{sql20}"


# ==================== ② 阈值过滤必须是 HAVING，不能是 WHERE ====================


def test_threshold_filter_uses_having_not_where():
    """② 过滤写在 HAVING 里；WHERE 里只出现周键，不出现「变化率」。

    改成 WHERE 会 1064（实测：`WHERE 变化率 <= -15` → MySQL 1064）。
    这不是风格问题——WHERE 在 SELECT 投影之前求值，认不出列别名。
    """
    sql = build_anomaly_sql("门店", "2026-W49", "2026-W48", -15.0)

    assert "HAVING 变化率" in sql, f"阈值过滤没走 HAVING：\n{sql}"
    # WHERE 段必须干净：只允许周键 IN，不允许出现变化率 / 阈值比较符
    where_part = sql.split("WHERE")[1].split("GROUP BY")[0]
    assert "变化率" not in where_part, f"WHERE 里出现了列别名，会 1064：\n{sql}"
    assert "<=" not in where_part, f"WHERE 里出现了阈值比较，会 1064：\n{sql}"


# ==================== ③ 无 ORDER BY / LIMIT ====================


def test_anomaly_sql_has_no_order_or_limit():
    """③ 异常表没有「前 N」概念，有几家报几家。

    与贡献度模板**相反**（那边恒有 ORDER BY + LIMIT 10），这是两条分支
    在语义上的真实差异，不是实现遗漏：
      贡献度问「哪几家（最严重的）」→ Top10 是问法的定义
      异常问「哪些骤降了」→ 阈值已界定范围，再截断等于瞒报
    """
    sql = build_anomaly_sql("门店", "2026-W49", "2026-W48", -15.0)

    assert "ORDER BY" not in sql, f"异常表不该有 ORDER BY：\n{sql}"
    assert "LIMIT" not in sql, f"异常表不该有 LIMIT：\n{sql}"

    # 反过来钉住：贡献度模板**必须**有，否则上面的断言将来可能被「统一掉」
    contrib = build_contribution_sql("门店", "2026-12", "2026-11")
    assert "ORDER BY 差值 ASC" in contrib
    assert "LIMIT 10" in contrib


# ==================== ④ 周键与粒度必须双向对得上 ====================


def test_period_key_matches_granularity():
    """④ 键与粒度对不上就返回 None，绝不「看起来像就用」。

    放过错配会拼出 `month_key = '2026-W49'` —— 一个恒假条件。
    查询不报错、静静返回 0 行，用户以为「没有异常」，实际是条件根本不可能成立。
    这类静默错误比报错难发现得多。
    """
    # 对得上
    assert _period_key_of("2026-W49", "week") == "2026-W49"
    assert _period_key_of("2026-12", "month") == "2026-12"

    # 键与粒度错配 → None（不能将就）
    assert _period_key_of("2026-W49", "month") is None
    assert _period_key_of("2026-12", "week") is None

    # 其他粒度的键一律 None
    assert _period_key_of("2026", "month") is None      # 年键
    assert _period_key_of("2026-11-30", "week") is None  # 日键
    assert _period_key_of(None, "week") is None
    assert _period_key_of("", "week") is None


# ==================== ⑤ 「掉得最多」按粒度分流，不靠词表 ====================


def test_dropped_most_routes_by_granularity():
    """⑤ 同一句「哪些门店掉得最多」，周粒度走 anomaly、月粒度走 contribution。

    这两个词表里都有「掉得最多」，靠词表**分不出来**——这正是粒度该回答的
    问题：周粒度问的是「找离群点」，月粒度问的是「找对总差异影响最大的」。
    两条路径的输出形态本来就不同（变化率 vs 占总差比例）。

    如果哪天有人为了「去重」把「掉得最多」从某一组删掉，这条测试会红。
    """
    q = "本周哪些门店销售额掉得最多"

    # 周粒度 → anomaly
    wk, _ = _run(_state(q, week_key="2026-W49", compare_with="2026-W48"))
    assert wk.get("analysis_intent") == "anomaly", f"周粒度没走异常分支：{wk}"
    assert "变化率" in wk["sql"]
    assert "占总差比例" not in wk["sql"]

    # 月粒度 → contribution（同一句问句、只换粒度）
    month_state = {
        "query": "本月哪些门店销售额掉得最多",
        "time_range": {
            "granularity": "month", "week_key": None, "month_key": "2026-12",
            "year_key": None, "start": 20261201, "end": 20261231,
            "compare_with": "2026-11",
        },
    }
    mo, _ = _run(month_state)
    assert mo.get("analysis_intent") == "contribution", f"月粒度没走贡献分支：{mo}"
    assert "占总差比例" in mo["sql"]
    assert "变化率" not in mo["sql"]


# ==================== ⑥ 声明缺字段/未启用必须炸 ====================


def test_bad_declaration_raises(tmp_path, monkeypatch):
    """⑥ 声明写坏必须抛，不能静默取默认值。

    阈值读错不会让程序崩溃，只会让整条异常链默默标错人——输出的仍是一张
    「本周跌了的门店」清单，看起来完全合法。所以宁可构建期就炸。

    三个反例，对应三种最容易写坏的方式：
      ① 缺 value（只写了 name，忘了数）
      ② operator 写成别的比较符（`>` / `=>` / `不小于`）
      ③ 条目存在但 enabled: false，调用方却仍按名字取
    """
    from app.agent import anomaly_map

    def _load(content, tmp):
        p = tmp / "bad.yaml"
        p.write_text(textwrap.dedent(content), encoding="utf-8")
        monkeypatch.setattr(anomaly_map, "ANOMALY_PATH", p)
        anomaly_map.load_anomaly_thresholds.cache_clear()
        return anomaly_map.load_anomaly_thresholds()

    try:
        # ① 缺 value
        with pytest.raises(AnomalyDeclarationError, match="缺 value"):
            _load(
                """
                version: 1
                thresholds:
                  - name: wow_drop
                    metric: wow
                    granularity: week
                    operator: "≤"
                """,
                tmp_path,
            )

        # ② operator 不是 ≤ / ≥
        with pytest.raises(AnomalyDeclarationError, match="operator"):
            _load(
                """
                version: 1
                thresholds:
                  - name: wow_drop
                    metric: wow
                    granularity: week
                    operator: "=>"
                    value: -15
                """,
                tmp_path,
            )

        # ③ 存在但未启用
        _load(
            """
            version: 1
            thresholds:
              - name: wow_drop
                metric: wow
                granularity: week
                operator: "≤"
                value: -15
                enabled: false
            """,
            tmp_path,
        )
        with pytest.raises(AnomalyDeclarationError, match="enabled: false"):
            threshold_for("wow_drop")

        # 名字根本不存在
        with pytest.raises(AnomalyDeclarationError, match="没有名为"):
            threshold_for("不存在的阈值")
    finally:
        anomaly_map.load_anomaly_thresholds.cache_clear()
