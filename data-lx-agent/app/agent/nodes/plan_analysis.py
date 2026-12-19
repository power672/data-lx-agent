"""分析意图规划节点（plan_analysis，M4 第 3 步：贡献度分解）

职责：识别「贡献度」意图，并用**固定 SQL 模板**生成 SQL。**不调用 LLM。**

为什么不让模型写这条 SQL：
贡献度表要求「分子与分母同源」——占比 = 某维度的差值 ÷ 总差值，而总差必须
由同一张表、同一口径算出。模型写这类多列自洽的 SQL 时，最容易犯的错是
分母换了口径（例如分母用全时段、分子用两窗口），结果占比加起来不是 100%
或每行都对、整体荒谬。固定模板把口径钉死，模型没有发挥空间，也就不会写错。

命中条件（三条**同时**满足，缺一不命中）：
  ① 问句含贡献类词（哪些/谁 + 拉下来/贡献/掉得最多/涨得最多）
  ② time_range.compare_with 存在（只有一个窗口谈不上「贡献」）
  ③ 问句里出现 dimension.yaml 已声明的维度名（门店/城市/大区/省区）

未命中一律 `return {}`——什么都不写，让主链路照常走 generate_sql。

**方向只影响 ORDER BY，不影响是否命中**（2026-12-19 补）：问句含上行词
（涨得最多/增长最多/拉高…）→ `ORDER BY 差值 DESC`；含下行词
（拉下来/掉得最多/下滑…）→ `ASC`；只有无方向词（贡献最大/贡献度）时默认 `ASC`。
默认值的理由见 `_order_direction()`：方向取决于总量往哪走，而本节点看不到总量。

## 三个坑（都是实测踩出来的，改动时不要「简化」掉）

① **分母必须同源**：总差用子查询从同一张表算，不能用 `SUM(...) OVER ()`。
   窗函数不能与同层 GROUP BY 共存，要套子查询；直接用标量子查询最省事。
② **IFNULL 必须有**：某店某月零行时 `SUM(CASE WHEN ...)` 返回 NULL，
   前端 `analyzeResult()`（`frontend/src/lib/chartMapping.ts:55-56`）用
   **第一行**的值判断列是不是数值列，`isNumeric(null)` 为假 → 该列被当成
   维度列 → 落成 chart 而不是 table。零行必须显示 0，不能显示 NULL。
③ **JOIN 省不掉**：`ads_store_month` 只有 `store_id`，展示要 `store_name`。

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
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.dimension_map import load_dimensions
from app.agent.state import DataAgentState
from app.core.log import logger

# 贡献度意图词。分三层：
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

# 命中用的全集。三者并集——方向分组只影响 ORDER BY，不影响「是否命中」。
_CHANGE_WORDS = _UP_WORDS + _DOWN_WORDS + _NEUTRAL_WORDS

# 维度名 → 模板参数。键必须与 conf/dimension.yaml 的 name 一致；
# 只做**声明里存在**的维度，声明里没有的一律不认（宁可退回模型，也不编一个）。
_STORE_DIM = "门店"
_SUPPORTED = ("门店", "城市", "大区", "省区")

# 事实表与时间列：当前只支持月粒度汇总表（200 行、口径最干净）。
# 品类/渠道要走 fact_order_line（543 万行、date_id 区间），留到下一步。
_FACT_TABLE = "ads_store_month a"
_TIME_COL = "a.month_key"
_MEASURE = "a.gmv"

TOP_N = 10


def _hit_change_intent(query: str) -> bool:
    """问句是否在问「谁/哪些 …… 拉下来/贡献/掉得最多/涨得最多」。"""
    if not any(w in query for w in _OBJECT_WORDS):
        return False
    return any(w in query for w in _CHANGE_WORDS)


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
        level = 2 if dim_name == "大区" else 3
        return {
            "dim_expr": f"anc.org_name",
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


def build_contribution_sql(dim_name: str, base_key: str, cmp_key: str,
                           top_n: int = TOP_N, order: str = "ASC") -> str:
    """固定模板：某维度在两窗口间的贡献度分解。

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

    p = _dim_params(dim_name)
    t1, t2 = base_key, cmp_key

    v_base = f"IFNULL(SUM(CASE WHEN {_TIME_COL} = '{t1}' THEN {_MEASURE} END), 0)"
    v_cmp = f"IFNULL(SUM(CASE WHEN {_TIME_COL} = '{t2}' THEN {_MEASURE} END), 0)"
    # 差值与占比都**必须把整个 X - Y 括起来**。
    # 修前写成 `ROUND({v_base} - {v_cmp} / NULLIF(...))`，因为 v_base/v_cmp 自带一对
    # 外层括号，实际展开成 `(X) - (Y) / NULLIF(...)` —— 除法先算，
    # 占比变成「当期 − 每元占比」这种无意义的数（实测算出 2,047,489%）。
    # 这是 2026-12-19 实跑抓到的真缺陷，单测 test_sql_percentage_parenthesized 钉住。
    diff_expr = f"({v_base}) - ({v_cmp})"
    diff = f"({diff_expr})"

    # 坑①：总差必须是**同一张表、同一口径**的标量子查询，不能用 OVER()。
    total = (
        f"(SELECT SUM(x.gmv) FROM ads_store_month x WHERE x.month_key = '{t1}')"
        f" - (SELECT SUM(x.gmv) FROM ads_store_month x WHERE x.month_key = '{t2}')"
    )

    where = f"{_TIME_COL} IN ('{t1}', '{t2}')"
    if p["extra_where"]:
        where += f" AND {p['extra_where']}"

    return (
        "SELECT\n"
        f"  {p['dim_expr']} AS 维度,\n"
        f"  {v_cmp} AS 对比期,\n"
        f"  {v_base} AS 当期,\n"
        f"  {diff} AS 差值,\n"
        f"  ROUND({diff} / NULLIF({total}, 0) * 100, 2) AS 占总差比例\n"
        f"FROM {_FACT_TABLE}\n"
        f"{p['join_sql']}\n"
        f"WHERE {where}\n"
        f"GROUP BY {p['dim_key']}, {p['dim_expr']}\n"
        f"ORDER BY 差值 {order}\n"
        f"LIMIT {top_n}"
    )


def _month_key_of(key: str | None) -> str | None:
    """时间键 → 月键；不是月粒度则返回 None（本模板只支持月）。

    周/年粒度的 `compare_with` 会是 `'2026-W49'` / `'2026'`，
    而 `ads_store_month` 只有 `month_key`。这种情形**不命中**（退回模型），
    而不是硬拼一个恒假的 `month_key='2026-W49'`。
    """
    if not key:
        return None
    import re

    if re.fullmatch(r"\d{4}-\d{2}", key):
        return key
    return None


async def plan_analysis(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """识别贡献度意图并生成固定模板 SQL；不命中则什么都不写。"""
    query = state.get("query") or ""
    time_range = state.get("time_range") or {}

    # 条件① 贡献类词
    if not _hit_change_intent(query):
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

    # 只支持月粒度：周/年键无法映射到 month_key，宁可退回模型
    base_key = _month_key_of(time_range.get("month_key"))
    cmp_month = _month_key_of(cmp_key)
    if not base_key or not cmp_month:
        logger.info(
            "plan_analysis：非月粒度窗口（base={} cmp={}），不命中",
            time_range.get("month_key"), cmp_key,
        )
        return {}

    order, why = _order_direction(query)
    sql = build_contribution_sql(dim_name, base_key, cmp_month, order=order)

    writer = runtime.stream_writer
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
