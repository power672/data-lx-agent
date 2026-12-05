"""E2E 全链路测试脚本（真实环境 · 连锁零售）

连接真实 MySQL / Qdrant / Elasticsearch + 真实 DeepSeek LLM，
对多个连锁零售典型业务问题进行端到端 NL2SQL 测试，流式输出执行进度与查询结果。

前置条件：
1. 已运行 `python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml` 构建知识库
2. dw 库已有模拟数仓数据（`python -m app.scripts.init_dw_tables` + `seed_dw_data`）
3. `conf/app_config.yaml` 中已填入真实 DeepSeek api_key

运行方式：
    python test_agent_e2e.py
"""

import asyncio

from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.llm import get_llm
from app.agent.state import DataAgentState
from app.clients import (
    dw_mysql_client_manager,
    embedding_client_manager,
    es_client_manager,
    meta_mysql_client_manager,
    qdrant_client_manager,
)
from app.core.log import logger
from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository

# 典型业务测试问题（连锁零售 · 自营超市）
TEST_QUESTIONS = [
    "华东区2025年的销售额是多少？",
    "哪个品类的销售额最高？",
    "钻石会员贡献了多少销售额？",
    "各渠道的订单量分布如何？",
    "2025年第三季度的客单价是多少？",
    "复购率是多少？",
]


def _make_state(query: str) -> DataAgentState:
    """构造完整初始状态（除 query 外均为默认值，由各节点逐步填充）。"""
    return DataAgentState(
        query=query,
        keywords=[],
        retrieved_columns=[],
        retrieved_metrics=[],
        retrieved_values=[],
        table_infos=[],
        metric_infos=[],
        date_info={},
        db_info={},
        sql="",
        error=None,
        blocked_reason=None,
        retry_count=0,
        chat_history=[],
    )


async def run_e2e():
    """执行 E2E 全链路测试。"""
    # 1. 初始化真实客户端（MySQL/Qdrant/ES/Embedding）
    meta_mysql_client_manager.init()
    dw_mysql_client_manager.init()
    qdrant_client_manager.init()
    es_client_manager.init()

    # 2. 初始化真实 DeepSeek LLM
    llm = get_llm()

    try:
        # 3. 组装 repository + context（复用同一批 session，供所有问题共享）
        async with (
            meta_mysql_client_manager.session_factory() as meta_session,
            dw_mysql_client_manager.session_factory() as dw_session,
        ):
            context = DataAgentContext(
                llm=llm,
                embedding_client=embedding_client_manager.get_client(),
                column_qdrant_repository=ColumnQdrantRepository(qdrant_client_manager.client),
                metric_qdrant_repository=MetricQdrantRepository(qdrant_client_manager.client),
                value_es_repository=ValueEsRepository(es_client_manager.client),
                meta_mysql_repository=MetaMysqlRepository(meta_session),
                dw_mysql_repository=DWMysqlRepository(dw_session),
            )

            # 4. 逐个问题跑流式调用
            for idx, question in enumerate(TEST_QUESTIONS, start=1):
                print("\n" + "=" * 70)
                print(f"问题 {idx}/{len(TEST_QUESTIONS)}：{question}")
                print("=" * 70)

                try:
                    async for chunk in graph.astream(
                        input=_make_state(question),
                        context=context,
                        config={"configurable": {"thread_id": f"e2e-{idx}"}},
                        stream_mode="custom",
                    ):
                        print(chunk)
                except Exception as e:
                    logger.error("问题「{}」执行失败：{}", question, str(e))
                    print(f"  ❌ 执行失败：{e}")

    finally:
        # 5. 释放资源
        await meta_mysql_client_manager.close()
        await dw_mysql_client_manager.close()
        await qdrant_client_manager.close()
        await es_client_manager.close()


def main():
    asyncio.run(run_e2e())


if __name__ == "__main__":
    main()
