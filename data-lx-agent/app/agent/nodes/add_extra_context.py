"""附加上下文节点（add_extra_context）

补充时间信息（日期/星期/季度）与数据库环境信息（方言/版本），
供 SQL 生成节点参考。
"""

from datetime import datetime

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState, DateInfoState
from app.core.log import logger


async def add_extra_context(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """补充时间与数据库信息。"""
    writer = runtime.stream_writer
    writer({"stage": "附加辅助上下文"})

    # 1. 时间信息
    today = datetime.today()
    date_info = DateInfoState(
        date=today.strftime("%Y-%m-%d"),
        weekday=today.strftime("%A"),
        quarter=f"Q{(today.month - 1) // 3 + 1}",
    )

    # 2. 数据库环境信息
    dw_mysql_repository = runtime.context["dw_mysql_repository"]
    db_info = await dw_mysql_repository.get_db_info()

    logger.info("附加上下文：日期信息 {}，数据库信息 {}", date_info, db_info)
    return {"date_info": date_info, "db_info": db_info}
