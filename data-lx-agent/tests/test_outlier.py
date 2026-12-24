"""跨店离群的模板与分流单测（M4 第 5 步）

被测：
  - app/agent/nodes/plan_analysis.py 的 `build_outlier_sql` / `_run_outlier` /
    `plan_analysis` 的 outlier 分支
  - app/agent/anomaly_map.py 的 `min_group_size` 解析

为什么这些断言值得存在：
离群分支和贡献度、异常两条一样**绕过 LLM**——模板错就是确定性地错，
没有任何一层会怀疑它。而它比前两条多三个特有的坑：

  ① **标准差必须是 STDDEV_SAMP**。n=1 时 SAMP→NULL、POP→0.0。选 POP 会给
     单店组算出 0，然后 `x/0` 只能靠 NULLIF 兜住；而且两者数值不等
     （n=5 时 SAMP 比 POP 大约 11.8%），换函数等于换了阈值含义。
  ② **必须两层**。实测 MySQL 8.0.46 对窗口函数别名报 3594，WHERE 和 HAVING
     都不认（窗口在两者求值之后才算）。所以「一层写完」不是风格偏好，是跑不跑得起来。
  ③ **「组太小」与「没有离群」是两件事**。前者要反问用户，后者是一条合法答案。
     若写成「先查有没有超阈值的店，没有就 clarify」，就会把「无异常」误报成
     「无法计算」——这正是本步花最多力气区分的地方。

不启服务、不连库、不调模型：被测的都是纯函数 / 桩仓库。
"""

import asyncio
import textwrap

import pytest

from app.agent.anomaly_map import threshold_for
from app.agent.nodes.plan_analysis import (
    OUTLIER_COLUMNS,
    build_group_size_sql,
    build_outlier_sql,
    plan_analysis,
    _sql_quote,
)


# ==================== 桩 ====================


class _StubWriter:
    def __init__(self):
        self.chunks = []

    def __call__(self, chunk):
        self.chunks.append(chunk)


class _StubRepo:
    """只实现 `execute_sql`。返回值由用例指定，用来模拟「组里有几家店」。"""

    def __init__(self, rows):
        self._rows = rows
        self.calls = []

    async def execute_sql(self, sql):
        self.calls.append(sql)
        return self._rows


class _StubRuntime:
    """`_run_outlier` 会用到 stream_writer 与 context["dw_mysql_repository"]。"""

    def __init__(self, rows=None):
        self.stream_writer = _StubWriter()
        self.context = {"dw_mysql_repository": _StubRepo(rows if rows is not None else [])}


def _month_state(query, month_key="2026-11", org_scope=None):
    """月粒度 state。字段形状照抄 resolve_time._range()，不多不少。

    离群**不需要** compare_with（单期截面），所以这里刻意不传——
    传了反而会掩盖「这条分支不需要对比窗口」这个设计。
    """
    st = {
        "query": query,
        "time_range": {
            "granularity": "month",
            "week_key": None,
            "month_key": month_key,
            "year_key": None,
            "start": 20261101,
            "end": 20261130,
            "compare_with": None,
        },
    }
    if org_scope is not None:
        st["org_scope"] = org_scope
    return st


def _run(state, rows=None):
    rt = _StubRuntime(rows)
    out = asyncio.run(plan_analysis(state, rt))
    return out, rt


@pytest.fixture
def swap_outlier(tmp_path, monkeypatch):
    """把 conf/anomaly.yaml 临时换成给定阈值，用完自动还原。

    为什么换配置而不是断言「SQL 里有 2.0」：后者把测试和当前配置绑死，
    配置一改测试就红，逼着人把测试改成新数字，于是测试退化成配置的回声。
    见 test_threshold_is_parameterized。
    """
    from app.agent import anomaly_map

    def _swap(value=2.0, min_group_size=5):
        p = tmp_path / "anomaly.yaml"
        p.write_text(
            textwrap.dedent(
                f"""
                version: 1
                thresholds:
                  - name: wow_drop
                    metric: wow
                    granularity: week
                    operator: "≤"
                    value: -15
                    basis: 测试用
                    min_abs_impact: 0
                    owner: test
                    enabled: true
                  - name: outlier_z
                    metric: gmv
                    granularity: month
                    operator: ">="
                    value: {value}
                    min_group_size: {min_group_size}
                    basis: 测试用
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


# ==================== ① STDDEV_SAMP，不是 STDDEV_POP ====================


def test_uses_stddev_sample_not_population():
    """① 必须 STDDEV_SAMP；且 n=1 的安全网是 NULLIF，不是靠 POP 返回 0。

    两种写法的差异不只是「名字不同」：
      n=1 → SAMP 返回 NULL（「1 家店的组没有离散度」），POP 返回 0.0
      n=5 → SAMP 比 POP 大约 11.8%（实测湖北 212288 vs 189876）
    换成 POP，同一份数据同一个 2σ 阈值会标出不同的店 —— 阈值含义被悄悄改了。
    """
    sql = build_outlier_sql("大区", "2026-11", 2.0, min_group_size=5)

    assert "STDDEV_SAMP(" in sql, f"没用样本标准差：\n{sql}"
    assert "STDDEV_POP" not in sql, f"混进了总体标准差：\n{sql}"
    # n=1 时 σ 为 NULL，`x/NULL` 已是 NULL；NULLIF 是显式声明「这里处理过除零」，
    # 让人不必去推演三值逻辑。
    assert "NULLIF(" in sql, f"缺少 NULLIF 除零保护：\n{sql}"


# ==================== ② 两层 SQL，过滤在外层 ====================


def test_two_layer_where_outside_window():
    """② 过滤必须在外层。内层只算，外层才筛。

    实测 MySQL 8.0.46 对窗口函数别名报 3594：
        ERROR 3594: You cannot use the alias 'z' of an expression
        containing a window function in this context.
    WHERE 与 HAVING **都不认**（窗口在两者求值之后才算），所以只能包一层。

    断言方式：内层（子查询里）不许出现 `组内店数 >=` / `偏离度 >=` 这类过滤，
    外层（`) t` 之后）必须两条都有。
    """
    sql = build_outlier_sql("大区", "2026-11", 2.0, min_group_size=7)

    assert ") t" in sql, f"没有外层包裹，窗口别名会被引用在非法位置：\n{sql}"

    inner, outer = sql.split(") t", 1)
    # 内层：窗口函数齐活，但一个过滤条件都不能有
    assert "WINDOW w AS (PARTITION BY" in inner, f"内层没定义分组窗：\n{sql}"
    assert "组内店数 >=" not in inner, f"内层出现了过滤（应在外层）：\n{sql}"
    assert "偏离度 >=" not in inner, f"内层出现了过滤（应在外层）：\n{sql}"

    # 外层：两条过滤都在，且 min_group_size 与 threshold 是传入的那两个数
    assert "WHERE 组内店数 >= 7" in outer, f"外层没有组大小过滤：\n{sql}"
    assert "偏离度 >= 2" in outer, f"外层没有阈值过滤：\n{sql}"
    # 显式声明处理过 NULL（n=1 时偏离度为 NULL）
    assert "偏离度 IS NOT NULL" in outer, f"外层缺 NULL 判断：\n{sql}"


def test_outlier_sql_shape_and_no_join_missing():
    """②' 回归：7 列 + 按偏离度 DESC + 组用 path 前缀两跳（不是 level 过滤）。

    为什么这条值得钉住：「大区/省区」若退回 `WHERE o.level=2` 会恒返回 0 行——
    查不报错、静静空表，用户以为「没有离群店」。这是本仓库踩过的坑
    （见 plan_analysis 模块 docstring），模板里必须保持 path 前缀写法。
    """
    sql = build_outlier_sql("大区", "2026-11", 2.0, min_group_size=5)

    # 列：门店 | 所属组 | 门店值 | 组内均值 | 组内标准差 | 偏离度 | 组内百分位
    head = sql.split("FROM (")[0]
    assert head.count(",") == OUTLIER_COLUMNS - 1, f"外层列数不是 7：\n{sql}"
    for col in ("门店", "所属组", "组内均值", "组内标准差", "偏离度", "组内百分位"):
        assert col in head, f"外层少了「{col}」列：\n{sql}"
    assert "组内店数" not in head, f"「组内店数」只用于过滤，不该出现在结果里：\n{sql}"

    assert sql.rstrip().endswith("ORDER BY 偏离度 DESC"), f"没按偏离度降序：\n{sql}"

    # 大区/省区走 path 前缀两跳
    assert "anc.level = 2" in sql, f"大区没按 level 找祖先：\n{sql}"
    assert "CONCAT(anc.path, '%')" in sql, f"path 拼接方式不对（不要写成 '/%'）：\n{sql}"
    assert "'/%'" not in sql, f"path 拼了 '/%' 会变双斜杠，恒查不到：\n{sql}"


# ==================== ③ PERCENT_RANK ====================


def test_has_percent_rank():
    """③ 组内百分位必须算。

    它是与 z 互补的第二个指标：z 在这份右偏数据上只能标出「偏高」的一端
    （负向 min z = -1.40，1.5σ 一个都标不出），而百分位能指出真正的低销店
    （组内最后一名 pct=0.0）。只留 z，用户就无法判断「这家店是被同组拉高了，
    还是同组都在跌」。
    """
    sql = build_outlier_sql("省区", "2026-11", 2.0, min_group_size=5)

    assert "PERCENT_RANK()" in sql, f"没有组内百分位：\n{sql}"
    # 它必须按**同一个组**、按**同一个度量**排序，否则百分位与偏离度不同源
    assert "OVER (PARTITION BY" in sql, f"PERCENT_RANK 没按组分区：\n{sql}"
    assert "ORDER BY a.gmv" in sql, f"PERCENT_RANK 的排序度量和偏离度不一致：\n{sql}"


# ==================== ④ 组太小 → clarify，不生成 SQL ====================


def test_small_group_clarifies_without_sql(swap_outlier):
    """④ 组内店数 < min_group_size → 写 clarify，**不写 sql**。

    场景：「上海哪些门店 11 月销售额偏离同行」。若上海只有 1 家店，
    σ 无定义，算不出偏离度。此时若照常生成 SQL，SQL 里的
    `组内店数 >= 5` 会把整组滤掉 → 返回空表 → 用户读到的是
    「上海没有离群店」，而事实是「上海算不出离群」。

    文案必须含三要素（缺一条用户就没法行动）：
      ① 哪个组 + 实际几家  ② 为什么算不出  ③ 怎么办
    """
    swap_outlier(value=2.0, min_group_size=5)
    q = "2026 年 11 月上海哪些门店的销售额偏离所在省区的同行"

    # 仓库回 n=3（< 5）
    out, rt = _run(_month_state(q, org_scope={"org_name": "上海", "level": 3}), rows=[{"n": 3}])

    assert out.get("analysis_intent") == "outlier"
    assert "sql" not in out, f"组太小时不该生成 SQL：{out}"
    msg = out.get("clarify") or ""
    assert msg, f"组太小必须 clarify：{out}"
    assert "上海" in msg, f"文案没点名是哪个组：{msg}"
    assert "3" in msg and "5" in msg, f"文案没给出实际数与门槛：{msg}"
    assert "无法计算" in msg, f"文案没说清为什么算不出：{msg}"
    assert ("大区" in msg) or ("绝对" in msg), f"文案没给出出路：{msg}"

    # 确实去查了组大小，且查的是「省区」这一层（level=3 → 省区）
    assert len(rt.context["dw_mysql_repository"].calls) == 1
    assert "COUNT(*)" in rt.context["dw_mysql_repository"].calls[0]


# ==================== ⑤ 组够大但无人超阈值 → 空结果是合法答案 ====================


def test_large_group_returns_sql_not_clarify(swap_outlier):
    """⑤ 组够大就生成 SQL，**不预判有没有结果**。

    这是本步最容易被「优化」掉的语义：若写成「先查有没有超阈值的店，
    没有就 clarify」，就把「这个组没有离群店」误报成「这个组算不出」。
    前者是一条合法答案（空表 = 无异常），后者是把问题抛回给用户。

    所以判定只看**组内总店数**，不看**超阈值的店数**——模板不预判结果。
    """
    swap_outlier(value=2.0, min_group_size=5)
    q = "2026 年 11 月华东哪些门店的销售额偏离所在大区的同行"

    # 华东 39 家（≥ 5）
    out, rt = _run(_month_state(q, org_scope={"org_name": "华东", "level": 2}), rows=[{"n": 39}])

    assert out.get("analysis_intent") == "outlier"
    assert "clarify" not in out, f"组够大不该反问，空结果是合法答案：{out}"
    sql = out.get("sql") or ""
    assert sql, f"组够大必须生成 SQL：{out}"
    assert "STDDEV_SAMP(" in sql
    # 阈值照旧来自声明，不是「查过没结果就改口径」
    assert "偏离度 >= 2" in sql, f"阈值没进 SQL：\n{sql}"


def test_unknown_group_degrades_to_global_scan(swap_outlier):
    """⑤' 问句没点名组织 → 不查组大小，直接全局扫描。

    理由：「哪些店偏离同行」没指定范围，就是要扫全部组，各组的店数由
    SQL 的 `组内店数 >= N` 逐个过滤。在校验阶段挑一个组代表全体是错的
    （挑哪个都不对）。所以这条路径下**一次 COUNT 都不该发**。
    """
    swap_outlier(value=2.0, min_group_size=5)

    out, rt = _run(_month_state("2026 年 11 月哪些门店的销售额明显偏离同行的水平"))

    assert "clarify" not in out, f"没点名组织不该反问：{out}"
    assert out.get("sql"), f"该直接生成 SQL：{out}"
    assert rt.context["dw_mysql_repository"].calls == [], "没点名组织却查了组大小"
    # 没指定分组维度时默认按大区（唯一所有组都 ≥10 家的层级）
    assert "anc.level = 2" in out["sql"], f"默认分组维度不是大区：\n{out['sql']}"


# ==================== ⑥ 阈值与组大小从声明/参数来，不写死 ====================


def test_threshold_is_parameterized(swap_outlier):
    """⑥ 阈值和组大小都必须跟着声明变，不能是代码常量。

    做法是换 yaml 再断言 SQL —— 而不是断言「SQL 里有 2.0」。
    后者一改配置测试就红，逼着人把期望值改成新数字，测试退化成配置的回声。

    ⚠️ 这里同时钉住**两个**参数：5→3 会把 20 家小店拉进判定
    （省区 7 组不足 5 家），只测阈值会漏掉组大小也会静默漂移。
    """
    # 配置 A：2.0σ / 5 家
    swap_outlier(value=2.0, min_group_size=5)
    rule = threshold_for("outlier_z")
    sql_a = build_outlier_sql("大区", "2026-11", rule["value"], min_group_size=rule["min_group_size"])
    assert "偏离度 >= 2" in sql_a, sql_a
    assert "组内店数 >= 5" in sql_a, sql_a

    # 配置 B：2.5σ / 3 家 —— 两个数都得跟着变
    swap_outlier(value=2.5, min_group_size=3)
    rule = threshold_for("outlier_z")
    assert rule["value"] == 2.5 and rule["min_group_size"] == 3
    sql_b = build_outlier_sql("大区", "2026-11", rule["value"], min_group_size=rule["min_group_size"])
    assert "偏离度 >= 2.5" in sql_b, sql_b
    assert "组内店数 >= 3" in sql_b, sql_b
    assert "组内店数 >= 5" not in sql_b, f"组大小没跟着配置变：\n{sql_b}"

    # 直接传参也生效（builder 是纯函数，不读全局）
    sql_c = build_outlier_sql("大区", "2026-11", 3.25, min_group_size=9)
    assert "偏离度 >= 3.25" in sql_c, sql_c
    assert "组内店数 >= 9" in sql_c, sql_c


def test_min_group_size_must_be_positive():
    """⑥' 组大小为 0 或负数必须在构建期炸，不能生成一条恒真的 SQL。

    `组内店数 >= 0` 恒真 → 过滤形同不存在 → 1 家店的组也算 σ（NULL）→
    这些店因 `偏离度 IS NOT NULL` 被静默丢掉。用户看到的结果看起来正常，
    但少了一批本该被 clarify 点名的店。
    """
    for bad in (0, -1):
        with pytest.raises(ValueError, match="min_group_size"):
            build_outlier_sql("大区", "2026-11", 2.0, min_group_size=bad)


# ==================== ⑦ 组大小 SQL 必须真的能执行 ====================


def test_group_size_sql_has_no_bind_params():
    """⑦ 组大小 SQL **不能含绑定参数**，否则闸门静默失效（实测踩过）。

    这个坑的形态值得单独立一条测试，因为它**不会报错**：

      build_group_size_sql 原本写 `WHERE a.month_key = :p AND ... = :g`
      → 执行时 `InvalidRequestError: A value is required for bind parameter 'p'`
      （`DWMysqlRepository` 只有 `execute_sql(sql)`，没有带参数的入口）
      → `_run_outlier` 的 try/except 把它降级成「照常生成 SQL」并只记 warning
      → 问「南昌哪些店偏离同行」返回**空表**，用户读作「南昌没有离群店」，
        而真相是「南昌只有 1 家店，算不出 σ」——组太小闸门一次都没生效过。

    所以这里断言两件事：
      ① 不出现 `:p` / `:g` 这类绑定占位符
      ② 时间键与组名都以字面量形式出现（引号包住，走 `_sql_quote`）
    """
    import re

    sql = build_group_size_sql("城市", "2026-11", "南昌")

    # ① 不能有 `:name` 形式的绑定参数
    assert not re.search(r"(?<![:']):[a-z_]+", sql), f"SQL 含绑定参数，执行必炸：\n{sql}"

    # ② 两个字面量都到位
    assert "'2026-11'" in sql, f"时间键没被转成字面量：\n{sql}"
    assert "'南昌'" in sql, f"组名没被转成字面量：\n{sql}"
    # 组名过滤必须落在**该维度的表达式**上（城市 = s.city），不是恒真条件
    assert "s.city = '南昌'" in sql, f"组名没绑到城市维度：\n{sql}"

    # 单引号要转义，不能靠「组名里不会有引号」这个假设
    assert "'a''b'" in _sql_quote("a'b"), "单引号没转义，拼进 SQL 会截断字符串"


def test_group_size_sql_for_region_uses_two_hop():
    """⑦' 大区/省区的组大小也走 path 前缀两跳，不是 level 过滤。

    若这里退回 `WHERE o.level = 2`，COUNT 恒为 0 → n=0 < 5 →
    所有「按大区看」的问句都会被反问「华东只有 0 家店」。0 这个值
    看起来像「组是空的」，实际是「条件不可能成立」——又一个静默错误。
    """
    sql = build_group_size_sql("大区", "2026-11", "华东")

    assert "anc.level = 2" in sql, f"大区没按 level 找祖先：\n{sql}"
    assert "CONCAT(anc.path, '%')" in sql, f"path 拼接方式不对：\n{sql}"
    assert "anc.org_name = '华东'" in sql, f"组名没绑到大区维度：\n{sql}"
    assert "COUNT(*)" in sql, f"不是 COUNT 查询：\n{sql}"
