"""SQL 执行节点（execute_sql，约束 L3 核心）

执行前两级拦截：
1a 只读白名单（复用 sql_utils，前缀预筛）
1b AST 复检（sql_guard，防「合法开头 + 危险后缀」绕过）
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

    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    result = await dw_mysql_repository.execute_sql(sql)

    logger.info("执行 SQL 结果：{}", result)
    writer({"result": result})
    return {}
