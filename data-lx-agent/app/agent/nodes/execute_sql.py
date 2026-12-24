"""SQL 执行节点（execute_sql，约束 L3 核心）

执行前两级拦截：
1a 只读白名单（复用 sql_utils，前缀预筛）
1b AST 复检（sql_guard，防「合法开头 + 危险后缀」绕过）

执行后按角色做列级投影裁剪（M1b-2）：裁到列时先推 scope_notice，再推 result。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_guard import (
    GuardError,
    assert_no_dangerous_functions,
    assert_readonly,
    assert_single_statement,
    parse_sql,
)
from app.agent.sql_utils import is_readonly_sql
from app.agent.access_plan import AccessPlan
from app.agent.scope_columns import (
    column_allowed,
    denied_output_columns,
    referenced_source_columns,
    trim_by_output_columns,
)
from app.agent.state import DataAgentState
from app.core.log import logger


async def execute_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """执行只读 SQL 并流式返回结果。"""
    writer = runtime.stream_writer
    writer({"stage": "执行SQL并返回结果"})

    sql = state["sql"]

    # 1a 只读白名单拦截（约束 L3）
    if not is_readonly_sql(sql):
        raise ValueError(f"仅允许执行只读 SELECT 查询，已拦截危险 SQL：{sql[:100]}")

    # 1b AST 复检：前缀正则放行的语句，树结构未必只读。
    # 必须先查语句数——parse_sql 只取第一条，`SELECT 1; DROP ...` 会漏掉后半段。
    try:
        assert_single_statement(sql)
        ast = parse_sql(sql)
        assert_readonly(ast)
        assert_no_dangerous_functions(ast)
    except GuardError as e:
        raise ValueError(f"AST 校验拦截：{e}")

    # 1c 引用不可见列即拒（M1b-2）：执行前拦，不留「能跑但结果被裁」的中间态。
    # 覆盖 SELECT / WHERE / GROUP BY / JOIN ON 等所有位置——WHERE cost > 100
    # 同样是在用不可见字段，若只在投影后裁列，这类查询会「正常执行」并泄露存在性。
    allowed = (state.get("access_plan") or AccessPlan.from_identity(state.get("identity"))).allowed
    used = referenced_source_columns(sql)
    denied_refs = [c for c in used if not column_allowed(c, allowed)]
    if denied_refs:
        logger.warning(
            "拒绝引用不可见列：allowed={} denied={}", sorted(allowed), sorted(denied_refs)
        )
        raise ValueError(
            f"该问题涉及你无权查看的字段：{'、'.join(sorted(denied_refs))}"
        )

    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    result = await dw_mysql_repository.execute_sql(sql)

    # 2 列级投影裁剪（M1b-2）：按「列敏感级别 ∈ 身份允许集合」求交，先推 scope_notice 再推 result
    # 保留这道是因为 1c 只解析得到「显式列名」，`SELECT *` 展开的真实列要等结果才知。
    denied = denied_output_columns(sql, result, allowed)
    result, trimmed = trim_by_output_columns(result, denied)
    if trimmed:
        # 必须早于 result 帧，前端才能在渲染数据前先显示提示
        writer({
            "scope_notice": {
                "trimmed": trimmed,
                "reason": f"列敏感级别不在身份允许集合内：allowed={sorted(allowed)}",
            }
        })
        logger.info("列级裁剪：allowed={} trimmed={}", sorted(allowed), trimmed)

    logger.info("执行 SQL 结果：{}", result)
    writer({"result": result})
    return {}
