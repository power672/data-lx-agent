"""SQL 执行节点（execute_sql，约束 L3 核心）

执行前做只读白名单拦截（复用 sql_utils），拦截一切 DML/DDL。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_utils import is_readonly_sql
from app.agent.state import DataAgentState
from app.core.log import logger


async def execute_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """执行只读 SQL 并流式返回结果。"""
    writer = runtime.stream_writer
    writer({"stage": "执行SQL并返回结果"})

    sql = state["sql"]

    # 只读白名单拦截（约束 L3）
    if not is_readonly_sql(sql):
        raise ValueError(f"仅允许执行只读 SELECT 查询，已拦截危险 SQL：{sql[:100]}")

    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    result = await dw_mysql_repository.execute_sql(sql)

    logger.info("执行 SQL 结果：{}", result)
    writer({"result": result})
    return {}
