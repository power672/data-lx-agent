"""SQL 校验节点（validate_sql）

用 EXPLAIN 预演 SQL，校验语法/对象/权限合法性（约束 L3）。
成功 error=None，失败 error=str(e)，不抛出异常（交由条件分支路由）。

兜底：generate_sql 按 prompt 规则输出 REFUSE 时，直接转成写意图拦截
（blocked_reason=write_intent），不再进 correct_sql 重试。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.nodes.guard_intent import REFUSE_MESSAGE
from app.agent.state import DataAgentState
from app.core.log import logger


async def validate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """校验 SQL 合法性。"""
    writer = runtime.stream_writer

    sql = state["sql"]

    # REFUSE 兜底：prompt 层拦下的写意图，转成与 guard_intent 一致的出口
    if sql.strip().upper() == "REFUSE":
        writer({"stage": "拒绝写入请求"})
        writer({"error": REFUSE_MESSAGE})
        logger.warning("generate_sql 返回 REFUSE，转为写意图拦截：query={}", state["query"])
        return {"blocked_reason": "write_intent"}

    writer({"stage": "校验SQL合法性"})

    dw_mysql_repository = runtime.context["dw_mysql_repository"]

    try:
        await dw_mysql_repository.validate_sql(sql)
        logger.info("SQL 验证正确：{}", sql)
        return {"error": None}
    except Exception as e:
        logger.info("SQL 验证失败：{}，错误：{}", sql, str(e))
        return {"error": str(e)}
