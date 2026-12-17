"""行级辖域注入节点（inject_scope，M1b-1）

把 `store_ids` 变成 `store_id IN (...)` 谓词，注入到**最早涉及事实表的那个 SELECT**。
为什么不注入最外层：M1a 实验已证，注入最外层会让子查询引用不到别名（1054 / 1064）。

失败即拒绝（铁律 P1），不降级放行。
幂等：用「上一次注入结果的 sha1」判断，避免纠错回环里重复注入。
"""

import hashlib

import sqlglot
from langgraph.runtime import Runtime
from sqlglot import exp

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger

DIALECT = "mysql"

# 需要注入辖域的事实表 / 汇总表（去库前缀后匹配）
SCOPE_TABLES = frozenset(
    {
        "fact_order",
        "fact_order_line",
        "dws_store_day",
        "dws_store_cate_day",
        "ads_store_week",
        "ads_store_month",
        "fact_target",
        "snapshot_inventory",
    }
)

# 字面量列表阈值：超过则改用子查询，避免 SQL 过长
LITERAL_LIMIT = 1000


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _escape(value: str) -> str:
    """转义单引号，防止 path 值破坏 SQL 字面量。"""
    return value.replace("\\", "\\\\").replace("'", "''")


def _build_condition(alias: str, store_ids: list[str], scope_paths: list[str]) -> exp.Expression:
    """构造 `alias.store_id IN (...)` 条件。

    ≤ LITERAL_LIMIT 用字面量列表；超过则用子查询按组织路径重算门店集合。
    store_id 在 dw 里是 varchar（形如 S00001），故字面量必须带引号。
    """
    if len(store_ids) <= LITERAL_LIMIT:
        joined = ", ".join(f"'{_escape(str(s))}'" for s in store_ids)
        return sqlglot.parse_one(f"{alias}.store_id IN ({joined})", dialect=DIALECT)

    conditions = " OR ".join(f"o.path LIKE '{_escape(p)}%'" for p in scope_paths)
    subquery = (
        "SELECT s.store_id FROM dw.dim_store s "
        "JOIN dw.dim_org o ON s.org_id = o.org_id "
        f"WHERE {conditions}"
    )
    return sqlglot.parse_one(f"{alias}.store_id IN ({subquery})", dialect=DIALECT)


def _append_condition(select: exp.Select, condition: exp.Expression) -> None:
    """把条件以 AND 追加到 SELECT 的 WHERE（原地修改）。

    注意：sqlglot 的 `where(..., append=True)` 返回副本、不改原树，
    因此这里手动 set("where")，保证修改落在遍历到的那个节点上。
    """
    existing = select.args.get("where")
    if existing is None:
        select.set("where", exp.Where(this=condition))
        return
    merged = exp.And(this=existing.this, expression=condition)
    select.set("where", exp.Where(this=merged))


async def inject_scope(state: DataAgentState, runtime: Runtime[DataAgentContext]) -> dict:
    """把辖域谓词注入 SQL，返回改写后的 SQL 与其 hash。"""
    writer = runtime.stream_writer

    sql = state.get("sql") or ""

    # REFUSE 哨兵：generate_sql 按 prompt 规则主动拒绝时输出这个字符串，
    # 它不是 SQL。必须原样放行，交给 validate_sql 的兜底转成 REFUSE_MESSAGE。
    # 不拦的话会被当成 SQL 解析 → 找不到事实表 → 报「无法定位需注入的门店
    # 维度表」，把「只能查询不能修改」的正确文案盖成技术错误。
    # 2026-12-17 实测：area_cs 问「长沙各门店的销售额是多少」触发。
    #
    # 位置必须在 store_ids 检查之前：即使 store_ids 为空，「模型主动拒绝」
    # 也是更准确的原因，不该报「未解析辖域」（由测试③ 锁住）。
    if sql.strip().upper() == "REFUSE":
        logger.info("inject_scope：上游为 REFUSE 哨兵，跳过注入")
        return {"sql": sql}

    store_ids = state.get("store_ids")

    if not store_ids:
        logger.warning("inject_scope：store_ids 为空，拒绝生成")
        return {"fatal_error": "未解析辖域，拒绝生成", "rejected_reason": "inject_failed"}

    # 幂等：本次 SQL 已注入过则跳过
    last_hash = state.get("last_injected_hash")
    if last_hash and last_hash == _sha1(sql):
        logger.info("inject_scope：SQL 未变且已注入过，跳过")
        return {}

    writer({"stage": "注入数据辖域"})

    try:
        ast = sqlglot.parse_one(sql, dialect=DIALECT)
    except Exception as e:  # noqa: BLE001
        logger.warning("inject_scope：解析失败 {}", e)
        return {"fatal_error": f"注入前解析失败：{e}", "rejected_reason": "inject_failed"}

    if ast is None:
        return {"fatal_error": "注入前解析失败：SQL 为空", "rejected_reason": "inject_failed"}

    scope_paths = state.get("scope_paths") or []
    if len(store_ids) > LITERAL_LIMIT and not scope_paths:
        logger.warning("inject_scope：门店集合超阈值但缺少 scope_paths")
        return {"fatal_error": "辖域过大且缺少 scope_paths，拒绝注入", "rejected_reason": "inject_failed"}

    # 按「所在的 SELECT」去重：同一 SELECT 内只注入一次（多张事实表 JOIN 时取首张的别名）
    target_selects: dict[int, tuple[exp.Select, str]] = {}
    for table in ast.find_all(exp.Table):
        if table.name not in SCOPE_TABLES:
            continue
        select = table.find_ancestor(exp.Select)
        if select is None:
            continue
        target_selects.setdefault(id(select), (select, table.alias_or_name))

    if not target_selects:
        logger.warning("inject_scope：未找到需注入的事实表，sql={}", sql)
        return {"fatal_error": "无法定位需注入的门店维度表，拒绝执行", "rejected_reason": "inject_failed"}

    # 逐个子句追加条件（AND 叠加，不动已有 OR）
    for select, alias in target_selects.values():
        _append_condition(select, _build_condition(alias, store_ids, scope_paths))

    new_sql = ast.sql(dialect=DIALECT)
    new_hash = _sha1(new_sql)

    logger.info(
        "inject_scope：注入 {} 处（stores={}，形式={}）",
        len(target_selects),
        len(store_ids),
        "字面量" if len(store_ids) <= LITERAL_LIMIT else "子查询",
    )
    writer({"stage": f"辖域注入完成（{len(store_ids)} 家门店）"})
    return {"sql": new_sql, "last_injected_hash": new_hash}