"""T16 Mock LLM 集成测试

用自定义 ScriptedLLM + Mock repository 替换真实依赖，验证：
1. 图从头到尾正常流转（stage 进度 + result 输出）
2. 三路并行召回
3. 条件路由（error 判断）
4. L4 重试上限：连续校验失败 3 次必须停止

不触发任何真实 LLM / 真实 SQL 执行 / 真实向量检索。
"""

import asyncio
from typing import Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.state import DataAgentState


# ==================== Mock 对象 ====================

class ScriptedLLM(BaseChatModel):
    """根据 prompt 关键词返回预设响应的 Mock LLM。"""

    script: dict = {}
    default: str = "[]"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager=None,
        **kwargs,
    ) -> ChatResult:
        prompt_text = messages[-1].content if messages else ""
        for keyword, response in self.script.items():
            if keyword in prompt_text:
                return ChatResult(
                    generations=[ChatGeneration(message=AIMessage(content=response))]
                )
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=self.default))]
        )

    @property
    def _llm_type(self) -> str:
        return "scripted-llm"


class MockEmbedding:
    """Mock 向量化客户端。"""

    async def aembed_query(self, text: str) -> list[float]:
        return [0.0] * 1024

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] * 1024 for _ in texts]


class MockQdrantRepository:
    """Mock Qdrant 向量库（search 返回空，召回为空）。"""

    async def search(self, embedding, score_threshold=0.6, limit=5):
        return []


class MockEsRepository:
    """Mock ES 全文索引（search 返回空）。"""

    async def search(self, keyword, threshold=0.6, limit=5):
        return []


class MockMetaMysqlRepository:
    """Mock 元数据库（空召回场景下不会被访问，提供占位）。"""

    async def get_column_info_by_id(self, column_id):
        return None

    async def get_key_column_by_table_id(self, table_id):
        return []

    async def get_table_info_by_id(self, table_id):
        return None


class MockDWMysqlRepository:
    """Mock 数仓（可配置 validate_sql 是否失败）。"""

    def __init__(self, validate_ok: bool = True):
        self.validate_ok = validate_ok

    async def get_db_info(self):
        return {"version": "8.0.36", "dialect": "mysql"}

    async def validate_sql(self, sql):
        if not self.validate_ok:
            raise Exception("模拟 SQL 校验失败：表不存在")

    async def execute_sql(self, sql):
        return [{"ok": 1}]


# ==================== 工具函数 ====================

def _make_context(llm: BaseChatModel, validate_ok: bool = True) -> DataAgentContext:
    """构造完整 mock context。"""
    return DataAgentContext(
        llm=llm,
        embedding_client=MockEmbedding(),
        column_qdrant_repository=MockQdrantRepository(),
        metric_qdrant_repository=MockQdrantRepository(),
        value_es_repository=MockEsRepository(),
        meta_mysql_repository=MockMetaMysqlRepository(),
        dw_mysql_repository=MockDWMysqlRepository(validate_ok=validate_ok),
    )


def _make_state(query: str) -> DataAgentState:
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


# ==================== 测试 ====================

async def test_normal_flow():
    """测试 1：正常流转（SQL 校验通过，一路跑到 execute_sql）。"""
    print("=" * 60)
    print("测试 1：正常流转")
    print("=" * 60)

    llm = ScriptedLLM(script={
        "字段语义扩展": '["订单金额", "销售额"]',
        "指标语义扩展": '["GMV"]',
        "取值语义扩展": '["西南"]',
        "候选表结构": "{}",
        "候选指标": "[]",
        "生成一条正确的": "好的，SQL如下：SELECT * FROM fact_order",
    })

    chunks = []
    async for chunk in graph.astream(
        input=_make_state("查询华东区销售额"),
        context=_make_context(llm, validate_ok=True),
        config={"configurable": {"thread_id": "mock-normal-flow"}},
        stream_mode="custom",
    ):
        chunks.append(chunk)

    stages = [c.get("stage") for c in chunks if "stage" in c]
    results = [c for c in chunks if "result" in c]

    print("  stage 进度序列:")
    for s in stages:
        print(f"    - {s}")
    print("  result 输出:", results)

    assert stages, "未输出任何 stage 进度"
    assert stages[-1] == "执行SQL并返回结果", f"最终 stage 异常: {stages[-1]}"
    assert results, "未输出 result"
    print("  ✅ 测试 1 通过：图从头跑到尾，无异常\n")


async def test_retry_limit():
    """测试 2：L4 重试上限（validate 持续失败，correct_sql 触发 3 次后停止）。"""
    print("=" * 60)
    print("测试 2：L4 重试上限（连续失败 3 次必须停止）")
    print("=" * 60)

    llm = ScriptedLLM(script={
        "字段语义扩展": "[]",
        "指标语义扩展": "[]",
        "取值语义扩展": "[]",
        "候选表结构": "{}",
        "候选指标": "[]",
        "根据错误信息修正": "SELECT * FROM still_bad_table",
        "生成一条正确的": "SELECT * FROM nonexistent_table",
    })

    correct_count = 0
    async for chunk in graph.astream(
        input=_make_state("测试重试上限"),
        context=_make_context(llm, validate_ok=False),  # validate 始终失败
        config={"configurable": {"thread_id": "mock-retry-limit"}},
        stream_mode="custom",
    ):
        if chunk.get("stage") == "SQL修正":
            correct_count += 1

    print(f"  correct_sql 触发次数: {correct_count}")
    assert correct_count == 3, f"应触发 3 次 correct_sql，实际 {correct_count} 次"
    print("  ✅ 测试 2 通过：连续失败 3 次后停止，未死循环\n")


async def main():
    await test_normal_flow()
    await test_retry_limit()
    print("=" * 60)
    print("T16 Mock 集成测试全部通过 ✅")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
