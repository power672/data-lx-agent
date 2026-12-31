"""分析意图规划节点（plan_analysis，M4 第 3–4 步：贡献度分解 / 异常判定）

职责：识别「贡献度」与「异常」两类意图，用**固定 SQL 模板**生成 SQL。
**不调用 LLM。**

为什么不让模型写这两条 SQL：
它们都要求「多列自洽」——贡献度的占比合计要 ≈100%、异常表的变化率要和
差额同号同源。模型写这类 SQL 最常见的错是口径漂移（分母换成别的窗口、
变化率的分子分母不是同一时段），结果每行单看都合法、整体荒谬。
固定模板把口径钉死，模型没有发挥空间，也就不会写错。

## 两条分支的判定条件（**先判异常，再判贡献**）

    条件② time_range.compare_with 存在（只有一个窗口谈不上「变化」）
    条件③ 问句里出现 dimension.yaml 已声明的维度名
    条件① 意图词命中，两条分支各有一套：
        anomaly（周粒度）：含 骤降/暴跌/异常/掉得最多 之一
        contribution（月粒度）：含 _CHANGE_WORDS 之一（上升/下降/无方向三组）

**「掉得最多」同时属于两套词表，靠粒度分流，不靠词表区分**（2026-12-19）：
查词分不出「本周哪些门店掉得最多」是要「异常清单」还是「降幅排行」——
这正是粒度该回答的问题。周粒度 → 异常（找离群点）；月粒度 → 贡献度
（找对总差异影响最大的），两条路径的输出形态本来就不同：
异常表列的是**变化率**，贡献表列的是**占总差比例**。

未命中一律 `return {}`——什么都不写，让主链路照常走 generate_sql。

**方向只影响 ORDER BY，不影响是否命中**：问句含上行词
（涨得最多/增长最多/拉高…）→ `ORDER BY 差值 DESC`；含下行词
（拉下来/掉得最多/下滑…）→ `ASC`；只有无方向词（贡献最大/贡献度）时默认 `ASC`。
默认值的理由见 `_order_direction()`：方向取决于总量往哪走，而本节点看不到总量。

## 四个坑（都是实测踩出来的，改动时不要「简化」掉）

① **分母必须同源**：总差用子查询从同一张表算，不能用 `SUM(...) OVER ()`。
   窗函数不能与同层 GROUP BY 共存，要套子查询；直接用标量子查询最省事。
② **IFNULL 必须有**：某店某期零行时 `SUM(CASE WHEN ...)` 返回 NULL，
   前端 `analyzeResult()`（`frontend/src/lib/chartMapping.ts:55-56`）用
   **第一行**的值判断列是不是数值列，`isNumeric(null)` 为假 → 该列被当成
   维度列 → 落成 chart 而不是 table。零行必须显示 0，不能显示 NULL。
③ **JOIN 省不掉**：`ads_store_month` 只有 `store_id`，展示要 `store_name`。
④ **阈值过滤必须写 HAVING，不能写 WHERE**（2026-12-19 实测）：
   `WHERE 变化率 <= -15` 直接 1064 语法错——MySQL 的 WHERE 在 SELECT 投影
   之前求值，不认列别名。这不是风格问题，是能不能跑的问题。

## 大区/省区为什么不能用 `dim_org.level` 过滤（2026-12-19 实测纠正）

`dimension.yaml` 原本写「大区：`JOIN dim_store s ON ... dim_org o ON s.org_id=o.org_id`
再 `WHERE o.level=2`」。**这条声明是错的**：实查 `dim_store.org_id` 指向的
100 个节点**全部是 level=4（城市）**，`WHERE o.level=2` 恒返回 0 行。

正确写法是**两跳 + path 前缀**：

    JOIN dim_org c   ON s.org_id = c.org_id                     -- c = 城市节点（level 4）
    JOIN dim_org anc ON anc.level = 2 AND c.path LIKE CONCAT(anc.path, '%')

取中文名（华东/华南）必须走这条；只按 path 分段取代码（R01）虽然也能分组，
但结果列里是代码不是名字，用户读不懂。

本次**不改 `dimension.yaml` 的声明条目**（它仍写着 level 过滤），但已在
`conf/dimension.yaml` 里给这两条加了「⚠️ 未实现，不要直接使用本条的 dim_filter」
的注释，并在 roadmap/11 记待升级项——声明与实际的不一致要单独处理，
不在本变更里夹带。

> 2026-12-31 `dimension-rollup` 变更已修：大区/省区声明改成
> `rollup: {from_level: 4, to_level: 2|3, on: path_prefix}`，
> `_dim_params()` 的 level 改为读 `rollup.to_level`（不再硬编码 2/3）；
> 【可切维度】段由 `dimension_map._join_hint()` 渲染为「两跳上卷」正确写法。
"""

from langgraph.runtime import Runtime

from app.agent.anomaly_map import threshold_for
from app.agent.context import DataAgentContext
from app.agent.dimension_map import load_dimensions
from app.agent.state import DataAgentState
from app.core.log import logger

# 意图词。分三层：
#   ① **受影响对象**（哪些/谁/哪个）
#   ② **变化方向**（分上行 / 下行两组，见 _UP_WORDS / _DOWN_WORDS）
#   ③ **无方向的贡献词**（贡献最大 / 贡献度 / 贡献）
# ① + (②或③) 才命中——只命中②里某个词（如「哪个品类掉得最多」里的「掉得最多」）
# 而问的其实是别的分析时，不会误判；只命中①（「哪些门店销售额最高」）
# 是描述性统计，不是贡献度，也不该命中。
_OBJECT_WORDS = ("哪些", "哪个", "谁", "那几家", "几家", "哪个门店")

# ── 上行：差值从负到正，先列「涨得最多」的 → ORDER BY 差值 DESC ──────────
# 放在 _DOWN_WORDS 之前判：两组词有交叠风险时（「涨得最多」不含下行词，
# 但「先判更具体的」这条规则要能扛住将来加词），上行优先。
_UP_WORDS = ("涨得最多", "涨最多", "增长最多", "上升最多", "拉高", "增加最多")

# ── 下行：差值从负到更负，先列「跌得最多」的 → ORDER BY 差值 ASC ──────────
_DOWN_WORDS = (
    "拉下来", "拉低的", "拉低", "拖累", "下滑", "减少最多",
    "掉得最多", "掉最多", "跌得最多", "降得最多",
)

# ── 无方向：语义上既可能是「拉下来最多」也可能是「涨得最多」，系统判不出 ──
# 详见 _order_direction() 的注释。
_NEUTRAL_WORDS = ("贡献最大", "贡献度", "贡献")

# 贡献度命中用的全集。三者并集——方向分组只影响 ORDER BY，不影响「是否命中」。
_CHANGE_WORDS = _UP_WORDS + _DOWN_WORDS + _NEUTRAL_WORDS

# ── 异常意图词（周粒度）──────────────────────────────────────────────
# 注意「掉得最多」**同时**在这里和 _DOWN_WORDS 里：它到底是「找离群点」
# 还是「降幅排行」，由粒度决定（见模块 docstring）。不要为了「去重」把它
# 从某一组删掉——删掉任何一处都会让对应粒度下的问句落空。
_ANOMALY_WORDS = ("骤降", "暴跌", "异常", "掉得最多")

# ── 跨店离群意图词（截面，M4 第 5 步）──────────────────────────────────
# 与 _ANOMALY_WORDS 的区别是**参照系**不同：
#   _ANOMALY_WORDS  = 「和自己过去比」（周环比，时序）
#   _OUTLIER_WORDS  = 「和同组同行比」（截面，同一时点）
# 「异常」一词两边都有——它本身不指定参照系，由粒度分流：
#   周粒度有 compare_with → 时序异常；单期无 compare_with → 截面离群。
# 这与「掉得最多」同时属两套词表是同一个设计：靠上下文分流，不靠词表去重。
_OUTLIER_WORDS = (
    "偏离", "离群", "异常", "偏离同行", "偏离所在", "明显高于同行",
    "明显低于同行", "不寻常", "特别高", "特别低",
)

# 离群的分组维度。**不含「门店」**：一个门店自成一组的离群度恒为 0
# （σ 无定义），把门店当组等于不做分组。
# 也不能用 store_type / 渠道等：它们不是组织维度，`_dim_params` 不认。
# 顺序 = **由具体到粗**（城市 > 省区 > 大区）。问句同时提到两个时取更具体的：
# 「偏离所在城市的同行」比「偏离所在大区」的对照范围窄，更贴近「同行」语义。
_OUTLIER_DIMS = ("城市", "省区", "大区")

# 维度名 → 模板参数。键必须与 conf/dimension.yaml 的 name 一致；
# 只做**声明里存在**的维度，声明里没有的一律不认（宁可退回模型，也不编一个）。
_STORE_DIM = "门店"
_SUPPORTED = ("门店", "城市", "大区", "省区")

# ── 事实表上下文：两种粒度各一套，builder 只认自己那套 ──────────────────
# 月粒度走汇总表（200 行、口径最干净）；周粒度没有等价汇总表能覆盖
# 「本周 vs 上周」的任意周对（ads_store_week 有数据，但周键由 dim_date 定义，
# 用 dws_store_day + JOIN dim_date 才能保证「周」的定义只有一处）。
_MONTH_CTX = {
    "fact_table": "ads_store_month a",
    "time_col": "a.month_key",
    "measure": "a.gmv",
    "extra_join": "",
    "label": "月",
}

_WEEK_CTX = {
    "fact_table": "dws_store_day a",
    "time_col": "d.week_key",
    "measure": "a.gmv",
    # dws_store_day 只有 date_id（int），周键在 dim_date 上。
    # 这是**唯一**一处能定义「哪几天算一周」的地方，不要改用其他表自带 week_key。
    "extra_join": "JOIN dim_date d ON a.date_id = d.date_id",
    "label": "周",
}

TOP_N = 10


def _hit_change_intent(query: str) -> bool:
    """问句是否在问「谁/哪些 …… 拉下来/贡献/掉得最多/涨得最多」。"""
    if not any(w in query for w in _OBJECT_WORDS):
        return False
    return any(w in query for w in _CHANGE_WORDS)


def _hit_anomaly_intent(query: str) -> bool:
    """问句是否在问「谁/哪些 …… 骤降/暴跌/异常」。

    ① 与贡献度共用（「哪些门店」是两类问句的共同形状），② 各用一套词——
    这样「哪些门店销售额最高」仍然不命中（它是描述性统计）。
    """
    if not any(w in query for w in _OBJECT_WORDS):
        return False
    return any(w in query for w in _ANOMALY_WORDS)


def _hit_outlier_intent(query: str) -> bool:
    """问句是否在问「谁/哪些**门店** …… 偏离同行/离群」。

    比 `_hit_anomaly_intent` 多两道闸：
      ① 必须出现「门店」——离群的最小单位是门店，不是品类/渠道
      ② 必须命中 _OUTLIER_WORDS

    只命中 _ANOMALY_WORDS 的「异常」**不算**离群：那句可能是
    「本周哪些门店销售额异常」（时序，该走第 4 步）。分流由粒度与
    compare_with 决定，见 plan_analysis 的分支顺序。
    """
    if not any(w in query for w in _OBJECT_WORDS):
        return False
    if _STORE_DIM not in query:
        return False
    return any(w in query for w in _OUTLIER_WORDS)


def _match_outlier_dim(query: str) -> str | None:
    """离群问句的**分组**维度。

    与 `_match_dimension` 的关键差异：必须排除「门店」。
    `_match_dimension` 取最长命中，而「哪些门店的销售额偏离所在大区的同行」
    里同时有「门店」(2 字) 和「大区」(2 字)，长度相同时它按 `_SUPPORTED` 顺序
    取到「门店」——但门店不能当分组维度（一组一家，σ 无定义）。

    规则：在 `_OUTLIER_DIMS` 里找问句提到的维度，**越具体越好**
    （省区优先于大区，因为「省区」的对照范围更窄、更符合「同行」语义）。
    一个都没提到时返回 None，由调用方决定退化成「按大区」还是 clarify。
    """
    declared = {d["name"] for d in load_dimensions()["dimensions"]}
    hits = [d for d in _OUTLIER_DIMS if d in declared and d in query]
    if not hits:
        return None
    # 三者都是 2 字，长度分不出具体程度，只能按 _OUTLIER_DIMS 的顺序取第一个。
    # 顺序因此在常量里就固定为「城市 → 省区 → 大区」，不要改。
    return hits[0]


def _order_direction(query: str) -> tuple[str, str]:
    """问句 → (排序方向, 判定依据)。返回 ('ASC'|'DESC', 'up'|'down'|'neutral')。

    判定顺序：**先判上行（更具体），再判下行，都不中默认 ASC**。

    为什么「贡献最大」不判方向（这是有意为之，不是遗漏）：
    它在「总量下降」的语境下等价于「拉下来最多」（负差值里绝对值最大的，
    正是 ASC 的第一行）；在「总量上升」的语境下等价于「涨得最多」
    （DESC 的第一行）。同一个词，方向完全取决于总量往哪走——而本节点
    **看不到总量**（那要先跑一次聚合；为排序方向多查一次库不值当，
    而且总量为零时方向更无从谈起）。

    系统判不出，就默认 ASC，并把差值符号留在结果里让用户自己看：
    负号 = 下降、正号 = 上升。这比猜错方向更诚实——猜错的话，
    用户看到的第一行是反的，且没有任何提示。

    其余无方向词（「贡献」「贡献度」）同理。
    """
    if any(w in query for w in _UP_WORDS):
        return "DESC", "up"
    if any(w in query for w in _DOWN_WORDS):
        return "ASC", "down"
    return "ASC", "neutral"


def _match_dimension(query: str) -> str | None:
    """从问句里认出维度名，返回 dimension.yaml 里声明的那个 name。

    按声明顺序**从长到短**匹配：「大区」与「省区」都是两字、不冲突；
    但「门店」可能出现在「各门店」里，而「城市」也可能与门店名混在一起。
    真冲突时取更具体的（先匹配 4 字再 2 字），避免「长沙」被当成「大区」这类误判
    （「长沙」不在声明里，不会被匹配，这里只是防止未来的多字维度被打断）。
    """
    declared = {d["name"] for d in load_dimensions()["dimensions"]}
    candidates = [n for n in _SUPPORTED if n in declared and n in query]
    if not candidates:
        return None
    return max(candidates, key=len)


def _dim_params(dim_name: str) -> dict:
    """维度名 → 模板的四个占位符（dim_expr / dim_key / join_sql / extra_where）。

    门店与城市都走 `dim_store` 一跳；大区/省区走 `dim_store → dim_org` 两跳，
    且**必须**用 path 前缀关联取上级（见模块 docstring：level 过滤恒 0 行）。
    """
    store_join = "JOIN dim_store s ON a.store_id = s.store_id"

    if dim_name == "门店":
        return {
            "dim_expr": "s.store_name",
            "dim_key": "s.store_id",
            "join_sql": store_join,
            "extra_where": None,
        }
    if dim_name == "城市":
        return {
            "dim_expr": "s.city",
            "dim_key": "s.city",
            "join_sql": store_join,
            "extra_where": None,
        }
    if dim_name in ("大区", "省区"):
        # level 从 conf/dimension.yaml 的 rollup.to_level 读（dimension-rollup 变更）：
        # 声明是唯一真相，这里不再硬编码 2/3，避免两处漂。
        dim = next((d for d in load_dimensions()["dimensions"] if d["name"] == dim_name), None)
        rollup = (dim or {}).get("rollup") or {}
        if "to_level" in rollup:
            level = rollup["to_level"]
        else:
            # 旧 yaml 无 rollup 声明时的兜底（大区 level=2 / 省区 level=3）
            level = 2 if dim_name == "大区" else 3
        return {
            "dim_expr": "anc.org_name",
            "dim_key": "anc.org_name",
            "join_sql": (
                f"{store_join} "
                "JOIN dim_org c ON s.org_id = c.org_id "
                f"JOIN dim_org anc ON anc.level = {level} "
                "AND c.path LIKE CONCAT(anc.path, '%')"
            ),
            "extra_where": None,
        }
    raise ValueError(f"未支持的维度：{dim_name}")


def _window_values(
    dim_name: str, t1: str, t2: str, ctx: dict
) -> tuple[dict, str, str, str, str]:
    """两窗聚合的公共层：贡献度与异常两个 builder 都从这里取。

    返回 5 元组 `(params, v_base, v_cmp, diff_expr, join_sql)`：
      params    —— `_dim_params()` 的四键（维度表达式/键/JOIN/附加过滤）
      v_base    —— **当期**（t1）的度量聚合，带 IFNULL（坑②）
      v_cmp     —— **对比期**（t2）的度量聚合，带 IFNULL（坑②）
      diff_expr —— `(当期) − (对比期)`，**整体带外层括号**（坑：运算符优先级）
      join_sql  —— 事实表需要的额外 JOIN（dim_date）+ 维表 JOIN

    为什么只抽这一层、不连判定一起抽：
    两个 builder 的共同部分恰好是「怎么把两窗的值算出来」（约 70%），
    差异在「怎么判定」——贡献度有分母、要 ORDER BY / LIMIT 取前 N；
    异常只有阈值过滤、没有前 N 概念。把那部分也抽进来，就得传五六个开关，
    分支比公共部分还长；不抽则四个维度 × 两个 builder 要复制八份 SQL 片段，
    复制出来的东西一定会漂。所以只抽「算法」，不抽「意图」。
    """
    p = _dim_params(dim_name)
    measure = ctx["measure"]
    time_col = ctx["time_col"]

    v_base = f"IFNULL(SUM(CASE WHEN {time_col} = '{t1}' THEN {measure} END), 0)"
    v_cmp = f"IFNULL(SUM(CASE WHEN {time_col} = '{t2}' THEN {measure} END), 0)"

    # 差值与任何后续运算都**必须把整个 X − Y 括起来**。
    # 修前写成 `ROUND({v_base} - {v_cmp} / NULLIF(...))`，因为 v_base/v_cmp 自带一对
    # 外层括号，实际展开成 `(X) - (Y) / NULLIF(...)` —— 除法先算，
    # 占比变成「当期 − 每元占比」这种无意义的数（实测算出 2,047,489%）。
    # 这是 2026-12-19 实跑抓到的真缺陷，单测 test_sql_percentage_parenthesized 钉住。
    diff_expr = f"({v_base}) - ({v_cmp})"

    join_sql = p["join_sql"]
    if ctx["extra_join"]:
        join_sql = f"{ctx['extra_join']}\n{join_sql}"

    return p, v_base, v_cmp, diff_expr, join_sql


def _bare(table_or_col: str) -> str:
    """`ads_store_month a` → `ads_store_month`；`a.month_key` → `month_key`。

    子查询里不能带外层的别名（`a`），也不能带外层表别名前缀的时间列——
    `x.a.month_key` 不合法。这里统一去掉。
    """
    return table_or_col.split()[0] if " " in table_or_col else table_or_col.split(".")[-1]


def build_contribution_sql(dim_name: str, base_key: str, cmp_key: str,
                           top_n: int = TOP_N, order: str = "ASC") -> str:
    """固定模板：某维度在两窗口间的贡献度分解（月粒度）。

    base_key = 当期（主窗口），cmp_key = 对比期（compare_with）。
    返回的 SQL 恒为 5 列：维度 | 对比期 | 当期 | 差值 | 占总差比例。

    差值的符号约定：**当期 − 对比期**（负数 = 下降）。
    `order` 由 `_order_direction()` 给出（不看总量，只看问句用词）：
      ASC  → 先列「跌得最多」的，答「谁拉下来的」
      DESC → 先列「涨得最多」的，答「谁涨起来的」
    默认 ASC：无方向词时按「拉下来」理解——这是本模板最初也是主流的问法。
    """
    if order not in ("ASC", "DESC"):
        raise ValueError(f"order 只能是 ASC / DESC，收到 {order!r}")

    ctx = _MONTH_CTX
    p, v_base, v_cmp, diff_expr, join_sql = _window_values(dim_name, base_key, cmp_key, ctx)
    diff = f"({diff_expr})"

    # 坑①：总差必须是**同一张表、同一口径**的标量子查询，不能用 OVER()。
    fact = _bare(ctx["fact_table"])
    tcol = _bare(ctx["time_col"])
    total = (
        f"(SELECT SUM(x.gmv) FROM {fact} x WHERE x.{tcol} = '{base_key}')"
        f" - (SELECT SUM(x.gmv) FROM {fact} x WHERE x.{tcol} = '{cmp_key}')"
    )

    where = f"{ctx['time_col']} IN ('{base_key}', '{cmp_key}')"
    if p["extra_where"]:
        where += f" AND {p['extra_where']}"

    return (
        "SELECT\n"
        f"  {p['dim_expr']} AS 维度,\n"
        f"  {v_cmp} AS 对比期,\n"
        f"  {v_base} AS 当期,\n"
        f"  {diff} AS 差值,\n"
        f"  ROUND({diff} / NULLIF({total}, 0) * 100, 2) AS 占总差比例\n"
        f"FROM {ctx['fact_table']}\n"
        f"{join_sql}\n"
        f"WHERE {where}\n"
        f"GROUP BY {p['dim_key']}, {p['dim_expr']}\n"
        f"ORDER BY 差值 {order}\n"
        f"LIMIT {top_n}"
    )


def build_anomaly_sql(dim_name: str, base_key: str, cmp_key: str,
                      threshold: float, operator: str = "≤",
                      min_abs_impact: float = 0.0) -> str:
    """固定模板：某维度在两周之间的环比异常（周粒度）。

    base_key = 本周，cmp_key = 上周。返回的 SQL 恒为 5 列：
    维度 | 上周 | 本周 | 变化率 | 差额。

    **没有 ORDER BY / LIMIT** —— 异常表没有「前 N」的概念，有几家报几家。
    上一层的 `validate_sql` 会按 LIMIT_CAP（1000）兜底补 LIMIT，那只防
    结果集过大，不改变「全量列出」的语义。

    `threshold` 由**调用方**从 conf/anomaly.yaml 读入，不在这里写死：
    写死的话用户改阈值要改代码，而阈值是运营判断、不是代码常量。
    本函数只负责「把给定的数正确地写进 HAVING」。

    `min_abs_impact` > 0 时额外要求 |差额| ≥ 该额度，用来滤掉
    「小店跌了 100 元的 90%」这类噪声。默认 0 = 不启用。
    """
    ctx = _WEEK_CTX
    p, v_base, v_cmp, diff_expr, join_sql = _window_values(dim_name, base_key, cmp_key, ctx)

    # 变化率 = (本周 − 上周) / 上周。分母用 NULLIF 防 0；
    # 上周为 0 时返回 NULL，`NULL <= -15` 为 NULL（不为真）→ 该店不进结果集。
    # 这是有意的：上周没营业、本周有营业，那不是「骤降」，是「新开/复业」。
    rate = f"ROUND(({diff_expr}) / NULLIF({v_cmp}, 0) * 100, 2)"

    where = f"{ctx['time_col']} IN ('{base_key}', '{cmp_key}')"
    if p["extra_where"]:
        where += f" AND {p['extra_where']}"

    # 坑④：阈值过滤必须写 HAVING。写 WHERE 变化率 <= -15 会 1064——
    # MySQL 的 WHERE 在投影之前求值，不认 SELECT 里的列别名。
    # 声明文件里人写的是 `≤` / `≥`（可读），SQL 里必须翻成 `<=` / `>=`：
    # MySQL 不认 Unicode 比较符，直接拼 `≤` 会 1064。
    # 方向由此处的 operator 参数显式传入，不从 threshold 的符号**推断**——
    # 「阈值是负数所以一定是降」这条推理在 min_abs_impact>0 或将来加涨幅条目时失效。
    op_sql = "<=" if operator == "≤" else ">="
    # 阈值来自 YAML，是 float（-15 读进来是 -15.0）。拼进 SQL 前收敛成最短形式：
    # `HAVING 变化率 <= -15.0` 能跑，但和用例里写的 `-15` 对不上，
    # 将来若做「SQL 文本比对」会莫名其妙地不等。
    thr = f"{threshold:g}"
    having = f"HAVING 变化率 {op_sql} {thr}"
    if min_abs_impact > 0:
        having += f" AND ABS(差额) >= {min_abs_impact:g}"

    return (
        "SELECT\n"
        f"  {p['dim_expr']} AS 维度,\n"
        f"  {v_cmp} AS 上周,\n"
        f"  {v_base} AS 本周,\n"
        f"  {rate} AS 变化率,\n"
        f"  ({diff_expr}) AS 差额\n"
        f"FROM {ctx['fact_table']}\n"
        f"{join_sql}\n"
        f"WHERE {where}\n"
        f"GROUP BY {p['dim_key']}, {p['dim_expr']}\n"
        f"{having}"
    )


# ── 跨店离群（M4 第 5 步）────────────────────────────────────────────────
# 与上面两个 builder 的**根本差异**：
#   贡献度 / 异常：GROUP BY 维度 → 每组一行 → 比两个时间窗
#   离群：         **不 GROUP BY**（粒度是门店）→ 窗口函数按组算统计量 → 看自身偏离
# 所以不复用 `_window_values()`。它算的是「SUM(CASE WHEN 时间=X THEN 度量)」，
# 是**时间窗**；本函数需要的是「PARTITION BY 组」的**分组窗**。两者都叫窗口，
# 但一个是时间维、一个是分组维，混用会得到一个既不分组、也比不了时间的怪 SQL。
# 复用的只有 `_dim_params()`（维度表达式与 JOIN 路径）—— 那才是真正共通的部分。

# 离群结果集的列数（7 列）。与 gold 一致，改列必须同步改用例。
OUTLIER_COLUMNS = 7


def build_outlier_sql(
    dim_name: str,
    period_key: str,
    threshold: float,
    min_group_size: int = 5,
    value_col: str = "a.gmv",
    metric_label: str = "门店值",
) -> str:
    """固定模板：某一期里，各门店相对**同组同行**的离群程度（截面）。

    dim_name   分组维度（大区 / 省区 / 城市）。**不是**被分组的对象——
               被比较的永远是「门店」，dim_name 只决定「谁跟谁比」。
    period_key 单期时间键，如 `'2026-11'`（月粒度）。**没有对比窗口**：
               离群是「同时点上店与店之间」的差异，不是时序变化。
    threshold  偏离度阈值（σ 倍数）。由调用方从 conf/anomaly.yaml 的
               outlier_z 读入，不在这里写死。
    min_group_size 组内最少店数。低于此数的组整组不参与判定。
    value_col  被比较的度量表达式（默认 `a.gmv`；可传 `a.gmv/s.area_sqm` 等）。

    ── 为什么是两层 SQL（这是本模板唯一不能省的复杂度）──────────────
    单层写不出来。实测 MySQL 8.0.46：
        SELECT ..., ABS(x - AVG(x) OVER (...))/... AS z ... HAVING z >= 2
        → ERROR 3594: You cannot use the alias 'z' of an expression
          containing a window function in this context.
    `HAVING` 也不认窗口函数别名（比第 4 步的「WHERE 不认列别名」更严——
    那里换 HAVING 就行，这里换哪个子句都不行，因为窗口在 WHERE/HAVING
    求值**之后**才算）。所以过滤必须放到外层，对内层算好的列做 WHERE。

    ── 为什么用 STDDEV_SAMP 而不是 STDDEV_POP ─────────────────────────
    实测 n=1 时：STDDEV_SAMP → NULL，STDDEV_POP → 0.0。
      · 选 SAMP：n=1 的组「没有离散度」→ NULL → `x/NULL` 为 NULL →
        `NULL >= 2` 不为真 → 该店自动不入选。语义正确。
      · 若选 POP：n=1 给 0，除以 0 —— 没有 NULLIF 就是除零报错，
        有 NULLIF 才碰巧也不入选。**靠 NULLIF 兜住一个本就不该出现的 0，
        不如从一开始就别产生它。**
    两者数值也不等：n=5 时 SAMP 比 POP 大约 11.8%（实测湖北 212288 vs 189876）。
    换函数等于换了阈值含义，不能随手改。

    ── 为什么偏离度要取 ABS ─────────────────────────────────────────
    离群是**双向**的：太高和太低都是异常（第 4 步的 wow_drop 才是单向「只标降」）。
    阈值声明里写的是 `operator: ≥`，配合 ABS 后同时覆盖两侧。

    ── 为什么组内店数也 SELECT 出来 ─────────────────────────────────
    它是阈值判定的一部分（`组内店数 >= min_group_size`），留在结果里
    才能让人复核「这家店是和多少家比的」。省掉它，用户看到 σ 无法判断可信度。
    """
    if min_group_size < 1:
        raise ValueError(f"min_group_size 必须 ≥ 1，收到 {min_group_size}")

    p = _dim_params(dim_name)
    if p["join_sql"].find("dim_store") < 0:
        raise ValueError(f"维度「{dim_name}」的 JOIN 里没有 dim_store，无法按门店取值")

    # 组名表达式。`_dim_params` 对 大区/省区 给的是 `anc.org_name`，
    # 对 城市 给的是 `s.city` —— 两者都能直接当 PARTITION BY 的键。
    grp = p["dim_expr"]
    # 组键：与大区/省区用 org_name 不同，需要保证同名的不同组不会被合并。
    # 城市用 `s.city`（同一城市名就是一个城市），大区/省区用 `anc.org_name`
    # （一个 org 一个名），所以**一律用 dim_expr 作为分组键**——因为
    # `_dim_params` 里 dim_key 与 dim_expr 对这两种维度本就同值或等价。
    # 门店维度不在此处出现（_OUTLIER_DIMS 已排除）。

    fact = _MONTH_CTX["fact_table"]          # ads_store_month a
    time_col = _MONTH_CTX["time_col"]        # a.month_key
    join_sql = p["join_sql"]

    where = f"{time_col} = '{period_key}'"
    if p["extra_where"]:
        where += f" AND {p['extra_where']}"

    thr = f"{threshold:g}"

    # 内层：门店粒度，一行一店，用窗口函数带出组内统计量。
    # 具名 WINDOW 子句而非把 PARTITION BY 写三遍——同一个分区定义重复四次
    # 迟早有一处改漏（改三处忘一处 → 均值按大区、σ 按省区，结果照样能跑）。
    inner = (
        "SELECT\n"
        f"  s.store_name AS 门店,\n"
        f"  {grp} AS 所属组,\n"
        f"  ROUND({value_col}, 2) AS {metric_label},\n"
        f"  ROUND(AVG({value_col}) OVER w, 2) AS 组内均值,\n"
        f"  ROUND(STDDEV_SAMP({value_col}) OVER w, 2) AS 组内标准差,\n"
        f"  ROUND(ABS({value_col} - AVG({value_col}) OVER w)\n"
        f"        / NULLIF(STDDEV_SAMP({value_col}) OVER w, 0), 2) AS 偏离度,\n"
        f"  ROUND(PERCENT_RANK() OVER (PARTITION BY {grp} ORDER BY {value_col}), 4)"
        f" AS 组内百分位,\n"
        f"  COUNT(*) OVER w AS 组内店数\n"
        f"FROM {fact}\n"
        f"{join_sql}\n"
        f"WHERE {where}\n"
        f"WINDOW w AS (PARTITION BY {grp})"
    )

    # 外层：过滤。两个条件缺一不可——
    #   组内店数 >= min_group_size  小样本的 σ 没有统计意义，整组不判
    #   偏离度 >= threshold         阈值过滤（偏离度已取 ABS）
    # `偏离度 IS NOT NULL` 是必须的：n=1 时 σ 为 NULL → 偏离度为 NULL →
    # 上面那条 `NULL >= 2` 虽不为真、已能排除，但显式写出来能让人一眼看出
    # 「这里处理过 NULL」，不必去推演三值逻辑。
    return (
        "SELECT 门店, 所属组, " + metric_label + ", 组内均值, 组内标准差, 偏离度, 组内百分位\n"
        f"FROM (\n{inner}\n) t\n"
        f"WHERE 组内店数 >= {min_group_size}\n"
        f"  AND 偏离度 IS NOT NULL\n"
        f"  AND 偏离度 >= {thr}\n"
        f"ORDER BY 偏离度 DESC"
    )


def build_group_size_sql(dim_name: str, period_key: str, group_name: str) -> str:
    """查「某一个组在这一期有几家店」——组太小判定的唯一数据来源。

    为什么单独一条 SQL，而不是从离群结果里数：
    离群结果**只含超阈值的店**，数它的行数得到的是「异常店数」，
    不是「组内店数」。拿它判「组太小」会把「组有 39 家但只有 2 家异常」
    误判成「组只有 2 家」。

    ── 为什么用 `_sql_quote` 而不是参数绑定（2026-12-24 实测纠正）────────
    本函数最初写成 `:p` / `:g` 两个绑定参数，**跑不通**：
        (sqlalchemy.exc.InvalidRequestError) A value is required for bind parameter 'p'
    `DWMysqlRepository` 只有 `execute_sql(sql)`，没有带参数的执行入口
    （参数化要动 repository 接口，为一个 COUNT 加一个方法不划算）。
    而更糟的是失败的方式：`_run_outlier` 里那次 `try/except` 把它降级成
    "照常生成 SQL"，于是**整条组太小闸门静默失效**——问「南昌哪些店偏离同行」
    返回空表，用户以为「南昌没有离群店」，实际是「南昌只有 1 家店，算不出 σ」。
    这正是本步要避免的语义错误，却被一个参数绑定写法悄悄绕过了。

    改用 `_sql_quote()` 拼字面量：组名来自 `resolve_org` 从 `dim_org.org_name`
    取出的**库内数据**（实测「南昌」/「华东」，不含引号），注入面窄；
    但 `_sql_quote` 仍做转义，不假设它永远安全。
    """
    p = _dim_params(dim_name)
    if p["join_sql"].find("dim_store") < 0:
        raise ValueError(f"维度「{dim_name}」的 JOIN 里没有 dim_store")

    where = (
        f"{_MONTH_CTX['time_col']} = {_sql_quote(period_key)}"
        f" AND {p['dim_expr']} = {_sql_quote(group_name)}"
    )
    if p["extra_where"]:
        where += f" AND {p['extra_where']}"

    return (
        "SELECT COUNT(*) AS n\n"
        f"FROM {_MONTH_CTX['fact_table']}\n"
        f"{p['join_sql']}\n"
        f"WHERE {where}"
    )


def _period_key_of(key: str | None, granularity: str | None) -> str | None:
    """时间键 → 该粒度的周期键；格式与 granularity 不符则返回 None。

    支持：`'2026-W49'` + week → 原样；`'2026-12'` + month → 原样；
    其余（含 `'2026'` 年键、`'2026-11-30'` 日键、键与粒度对不上）→ None。

    键与粒度**必须双向对得上**才算数：`('2026-W49', 'month')` 返回 None，
    而不是「看起来是周键就当时期用」。放过这种错配，后面会拼出
    `month_key = '2026-W49'` —— 一个恒假的条件，查询不报错、静静返回 0 行，
    用户以为「没有异常」，实际是条件根本不可能成立。
    """
    if not key:
        return None
    import re

    if granularity == "week":
        return key if re.fullmatch(r"\d{4}-W\d{2}", key) else None
    if granularity == "month":
        return key if re.fullmatch(r"\d{4}-\d{2}", key) else None
    return None


# 粒度 → time_range 里承载主窗口键的字段名。三处口径必须与 resolve_time 一致。
_GRAN_FIELD = {"week": "week_key", "month": "month_key"}


def _sql_quote(value: str) -> str:
    """把字符串转成 MySQL 字面量（单引号内，反斜杠与单引号转义）。

    为什么需要它：`build_group_size_sql` 要按组名过滤，而组名来自
    `resolve_org` 从 `dim_org.org_name` 取出的值。那条路径是**库内数据**，
    不是原始用户文本，注入面很窄；但「窄」不等于「没有」——
    org_name 是配置/造数写进去的，不该假设它永远不含引号。
    做一个几行的转义，比在这里论证「不可能有引号」便宜。
    （真正的参数化要改 repository 接口，为一个 COUNT 加一个方法不划算。）
    """
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def _too_small_message(group_name: str, n: int, min_group: int) -> str:
    """组太小 → 反问文案。

    文案里必须给出三条信息，缺一条用户就没法行动：
      ① 哪个组 + 实际几家   （「南昌只有 1 家店」）
      ② 为什么算不出        （「少于 5 家，无法计算组内分布」）
      ③ 怎么办              （「改为按大区看 / 直接看这几家店的绝对数值」）
    只写「数据不足」等于把问题抛回给用户。
    """
    return (
        f"{group_name}只有 {n} 家店，少于 {min_group} 家，无法计算组内分布"
        f"（标准差在小样本上没有统计意义）。"
        f"要不要改为按大区看，或直接看这几家店的绝对销售额？"
    )


# org level → 分组维度名。问句点名的组织属于哪一层，就用那层当分组维度。
# 例：「上海各门店偏离同行」→ org_scope.level=3（省区）→ 按省区比。
# 拿 level 反推比在问句里再猜一次城市名可靠：level 来自 dim_org 的真实数据。
_LEVEL_TO_DIM = {2: "大区", 3: "省区", 4: "城市"}


async def _run_outlier(query: str, time_range: dict, state, runtime) -> dict:
    """离群分支：判组大小 → 生成模板 SQL 或写入 clarify。

    分三种结局，**必须区分**（这是本步最容易把「没有」说成「算不出」的地方）：

      组内店数 < min_group_size → clarify    「这个组算不出」
      组够大 + 有人超阈值       → 正常 SQL   「这几家偏离」
      组够大 + 无人超阈值       → 正常 SQL   「没有异常」（空结果，不 clarify）

    后两种**走同一条 SQL**：模板不预判有没有结果，直接查。
    空结果就是「无异常」，是一条合法答案，不该反问用户。
    若按「先查有没有超阈值的店，没有就 clarify」写，就把
    「无异常」误报成「无法计算」——正是本步要避免的语义错。

    判定时机在**模板生成阶段**（这里），不是执行后：
    执行后拿不到「组里本来有几家店」（结果集只含超阈值的店），
    那时候想区分已经晚了。
    """
    writer = runtime.stream_writer
    dim_name = _match_outlier_dim(query)

    # 问句没提分组维度 → 默认按大区（唯一 5 组全部 ≥10 家的层级）。
    # 不反问：用户问「哪些店偏离同行」时，「同行」最自然的默认理解就是同大区。
    # 但**必须在 stage 里说明按什么分的**，否则用户不知道对照范围。
    if dim_name is None:
        dim_name = "大区"
        logger.info("plan_analysis：离群问句未指明分组维度，默认按大区")

    # 单期：离群只用 month_key，不看 compare_with。
    period_key = _period_key_of(time_range.get(_GRAN_FIELD["month"]), "month")
    if not period_key:
        logger.info(
            "plan_analysis：离群意图但月键不可用（month_key={}，granularity={}），不命中",
            time_range.get("month_key"), time_range.get("granularity"),
        )
        return {}

    rule = threshold_for("outlier_z")
    min_group = rule["min_group_size"]

    # ── 组太小闸门 ────────────────────────────────────────────────────
    # 只在问句**点名了具体组织**时才查。没点名 = 全局扫描所有组，
    # 各组的店数由 SQL 的 `组内店数 >= N` 逐个过滤，
    # 不需要（也不该）在校验阶段挑一个组来代表全体。
    #
    # `resolve_org` 认 dim_org 里 level 2–4 的组织名，**城市名也在其中**：
    # 实测 `dim_org` 的 level=4 节点与 `dim_store.city` 的 25 个值是同一套
    # （交集 25/25，两向差集皆空）。所以「南昌」能被识别成 level=4，
    # 下面这条闸门对它有效——「南昌只有 1 家店」会走 clarify（已实测）。
    #
    # ⚠️ 但闸门算的是「组里**总共有**几家店」，不看「当前用户**能看见**几家店」。
    #    两者在按大区/省区受限的身份下会分叉：某区域用户被收窄到 6 家店，
    #    问「哪些店偏离所在大区的同行」时，闸门数到华东 39 家（≥5，放行），
    #    而 `inject_scope` 会把参与计算的店截成 6 家 —— σ 变成「这 6 家内部」
    #    的离散度，组名却仍写「华东」。此时结果是错的，但不报错、格式也对。
    #    修法要拿 `state["store_ids"]`（权限辖域）与组大小比，不是拿 org_scope
    #    （业务范围）比——两者在 resolve_scope 的 docstring 里明确是两回事，
    #    混用会把 hq 用户的正常问句也误调到更细的层级（实测过一次，已回滚）。
    #    已记 roadmap/11 待升级项，触发条件是「出现按区域受限身份的离群用例」。
    org_scope = state.get("org_scope") or {}
    group_name = org_scope.get("org_name")
    scope_level = org_scope.get("level") or 0

    if group_name:
        scope_dim = _LEVEL_TO_DIM.get(scope_level or 0, dim_name)
        sql_n = build_group_size_sql(scope_dim, period_key, group_name)
        repo = runtime.context["dw_mysql_repository"]
        try:
            rows = await repo.execute_sql(sql_n)
            n = int(rows[0]["n"]) if rows else 0
        except Exception as exc:
            # 查组大小失败不该让整条链路挂掉——降级为「照常生成 SQL」，
            # 由 SQL 自己的 `组内店数 >= N` 过滤。
            # 但**必须记 warning**：静默降级会让「组太小」这个语义丢失。
            logger.warning("plan_analysis：查组大小失败，降级为直接生成 SQL：{}", exc)
            n = None

        if n is not None and n < min_group:
            msg = _too_small_message(group_name, n, min_group)
            writer({"stage": f"样本不足：{group_name}仅 {n} 家店"})
            logger.info(
                "plan_analysis：离群意图但组太小（{}={} 家 < {}），改为 clarify，不生成 SQL",
                group_name, n, min_group,
            )
            return {"analysis_intent": "outlier", "clarify": msg}
        if n is not None:
            logger.info("plan_analysis：组大小校验通过（{}={} 家 ≥ {}）", group_name, n, min_group)

    sql = build_outlier_sql(
        dim_name, period_key, rule["value"],
        min_group_size=min_group,
    )
    writer({"stage": f"离群检测：按{dim_name}比较同行分布"})
    logger.info(
        "plan_analysis：命中离群意图，分组维度={}，期间={}，阈值=偏离度{:g}σ（来自 conf/anomaly.yaml 的 {}），"
        "组内最少 {} 家，SQL 由固定模板生成（未调用 LLM）",
        dim_name, period_key, rule["value"], rule["name"], min_group,
    )
    logger.info("离群模板 SQL：\n{}", sql)
    writer({"sql": sql})
    return {"analysis_intent": "outlier", "sql": sql}
async def plan_analysis(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """识别贡献度 / 异常 / 离群意图并生成固定模板 SQL；不命中则什么都不写。

    三条分支的判定条件**不完全相同**（这是本节点最容易改错的地方）：

        ║ 分支       ║ 意图词          ║ 需要 compare_with ║ 需要维度 ║
        ║ anomaly    ║ _ANOMALY_WORDS  ║ **要**（两窗）    ║ 要       ║
        ║ outlier    ║ _OUTLIER_WORDS  ║ **不要**（单期）  ║ 要       ║
        ║ contribution║ _CHANGE_WORDS  ║ **要**（两窗）    ║ 要       ║

    离群不需要对比窗口——它是「同一时点上店与店之间」的差异。
    若把它放在 `cmp_key` 检查之后，问「哪些店偏离同行」会因为
    `compare_with=None` 直接 return {}，整条分支永远走不到。
    """
    query = state.get("query") or ""
    time_range = state.get("time_range") or {}
    granularity = time_range.get("granularity")

    # ── ① 离群优先：它是唯一**不需要对比窗口**的分支，必须先分流 ──────────
    # 顺序理由：放在后面就要先过 cmp_key 检查，而没有对比窗口正是离群的常态。
    # 但也要让位给「周粒度 + 异常词」的时序场景——
    # 「本周哪些门店销售额异常」含「异常」但问的是环比骤降，
    # 判别式：周粒度 **且** 有 compare_with **且** 命中 _ANOMALY_WORDS。
    is_outlier = _hit_outlier_intent(query)
    is_anomaly = granularity == "week" and _hit_anomaly_intent(query)
    is_contrib = _hit_change_intent(query)

    # 时序异常优先于截面离群：两者词表都含「异常」，但前者有明确的
    # 「本周 vs 上周」语义，后者才是「和同行比」。
    if is_anomaly and time_range.get("compare_with"):
        is_outlier = False

    if is_outlier:
        return await _run_outlier(query, time_range, state, runtime)

    if not (is_anomaly or is_contrib):
        return {}

    # 条件② 必须有对比窗口
    cmp_key = time_range.get("compare_with")
    if not cmp_key:
        logger.info("plan_analysis：无对比窗口，不命中（query={}）", query)
        return {}

    # 条件③ 必须能识别已声明的维度
    dim_name = _match_dimension(query)
    if dim_name is None:
        logger.info("plan_analysis：未识别到已声明维度，不命中（query={}）", query)
        return {}

    writer = runtime.stream_writer

    if is_anomaly:
        base_key = _period_key_of(time_range.get(_GRAN_FIELD["week"]), "week")
        cmp_week = _period_key_of(cmp_key, "week")
        if not base_key or not cmp_week:
            logger.info(
                "plan_analysis：异常意图但周键不完整（base={} cmp={}），不命中",
                time_range.get("week_key"), cmp_key,
            )
            return {}

        # 阈值从声明里读，不在代码里写死，也不从数据算。
        rule = threshold_for("wow_drop")
        sql = build_anomaly_sql(
            dim_name, base_key, cmp_week,
            rule["value"], operator=rule["operator"],
            min_abs_impact=rule["min_abs_impact"],
        )

        writer({"stage": f"异常检测：按{dim_name}扫描环比骤降"})
        logger.info(
            "plan_analysis：命中异常意图，维度={}，窗口={} vs {}，阈值={}{:g}（来自 conf/anomaly.yaml 的 {}），SQL 由固定模板生成（未调用 LLM）",
            dim_name, base_key, cmp_week, rule["operator"], rule["value"], rule["name"],
        )
        logger.info("异常模板 SQL：\n{}", sql)
        writer({"sql": sql})
        return {"analysis_intent": "anomaly", "sql": sql}

    # ── 贡献度分支：只支持月粒度 ──────────────────────────────────────
    # 周粒度的贡献度不是「不支持」，是还没做：它需要「本周 vs 上周谁拉下来的」，
    # 而这两周中有一周可能不满 7 天（W50 只有 2 天），差值的可比性另有一套问题。
    # 宁可退回模型，也不拿月模板硬套周键（那会拼出恒假条件，静默返回 0 行）。
    base_key = _period_key_of(time_range.get(_GRAN_FIELD["month"]), "month")
    cmp_month = _period_key_of(cmp_key, "month")
    if not base_key or not cmp_month:
        logger.info(
            "plan_analysis：贡献度模板只支持月粒度（granularity={}，base={} cmp={}），不命中",
            granularity, time_range.get("month_key"), cmp_key,
        )
        return {}

    order, why = _order_direction(query)
    sql = build_contribution_sql(dim_name, base_key, cmp_month, order=order)

    writer({"stage": f"贡献度分析：按{dim_name}分解"})
    logger.info(
        "plan_analysis：命中贡献度意图，维度={}，窗口={} vs {}，排序={}（{}），SQL 由固定模板生成（未调用 LLM）",
        dim_name, base_key, cmp_month, order, why,
    )
    if why == "neutral":
        # 无方向词（如「贡献最大」）：方向取决于总量往哪走，本节点看不到总量，
        # 故默认 ASC（先列跌得最多的），并靠结果里的差值符号让用户自己判。
        logger.info(
            "plan_analysis：问句无明确方向词，默认 ORDER BY 差值 ASC"
            "（差值列保留正负号，供用户判断涨跌）"
        )
    logger.info("贡献度模板 SQL：\n{}", sql)
    writer({"sql": sql})

    return {"analysis_intent": "contribution", "sql": sql}
