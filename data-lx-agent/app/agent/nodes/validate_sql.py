"""SQL 校验节点（validate_sql）

用 EXPLAIN 预演 SQL，校验语法/对象/权限合法性（约束 L3）。
成功 error=None，失败 error=str(e)，不抛出异常（交由条件分支路由）。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def validate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """校验 SQL 合法性。"""
    writer = runtime.stream_writer
    writer({"stage": "校验SQL合法性"})

    sql = state["sql"]
    dw_mysql_repository = runtime.context["dw_mysql_repository"]

    try:
        await dw_mysql_repository.validate_sql(sql)
        logger.info("SQL 验证正确：{}", sql)
        return {"error": None}
    except Exception as e:
        logger.info("SQL 验证失败：{}，错误：{}", sql, str(e))
        return {"error": str(e)}
