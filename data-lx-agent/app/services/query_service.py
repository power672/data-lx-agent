"""查询接口核心业务逻辑（QueryService）

组装智能体上下文与状态，调用 graph.astream 流式执行，
将每个 chunk 序列化为 SSE 格式（约束 P1）。

关键健壮性设计：
1. 异常兜底：捕获一切异常（LangGraph 校验错误 / LLM 超时等），
   统一 yield error，绝不让 FastAPI 抛 500 导致 HTTP 连接断开。
2. 心跳：LLM 生成慢时定期 yield ": ping"（SSE 注释行），保持连接活跃。
3. 会话生命周期：repository 持有的 session 由 FastAPI 的 yield 依赖提供，
   在生成器被完整消费（响应结束）之前不会被 close（见 dependencies.py 注释）。
"""

import asyncio
import json
import time

from langchain_core.language_models import BaseChatModel
from langchain_huggingface import HuggingFaceEmbeddings

from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.state import DataAgentState
from app.core.audit import audit
from app.core.auth import Identity
from app.core.context import thread_id_ctx_var
from app.core.log import logger
from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.chat.chat_repository import ChatRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository

# SSE 心跳间隔（秒）：超过该时长无 chunk 输出则发送心跳
_HEARTBEAT_INTERVAL = 30

# 多轮对话记忆：仅保留最近 N 轮，控制 prompt 长度
_MAX_HISTORY = 5


def _sse_data(obj) -> str:
    """序列化 SSE 数据行（约束 P1：ensure_ascii=False 保留中文，default=str 兜底）。"""
    return f"data: {json.dumps(obj, ensure_ascii=False, default=str)}\n\n"


def _clarify_payload(values: dict | None, error_text: str | None = None):
    """从最终 state 里取出 clarify，拼成待推送的帧 payload；无则返回 None。

    抽成独立函数的理由：「推帧代码存在且行为正确」需要能被单测直接观测。
    原先这段逻辑内联在 async 生成器里，只能通过跑完整个图来验证，
    等于只验证了「state 里有值」，没验证「真的把这个帧推出去了」。

    三种情况不推 clarify 帧：
    - state 里没有 clarify
    - 有 fatal_error（致命错误优先，走 error 帧）
    - 流里已经出现过 error（错误已上报，不再追加反问误导用户）
    """
    if not values:
        return None
    clarify = values.get("clarify")
    if not clarify:
        return None
    if values.get("fatal_error") is not None:
        return None
    if error_text is not None:
        return None
    return {
        "clarify": {
            "message": clarify,
            "dropped": values.get("dropped_metrics") or [],
        }
    }


def _build_state(
    query: str,
    chat_history: list[dict],
    as_of: str | None = None,
    identity: Identity | None = None,
) -> DataAgentState:
    """构造完整初始状态（约束 P6：全字段初始化，非文档的只给 query）。"""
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
        chat_history=chat_history,
        org_scope=None,
        store_ids=None,
        scope_paths=None,
        last_injected_hash=None,
        fatal_error=None,
        rejected_reason=None,
        clarify=None,
        dropped_metrics=None,
        time_range=None,
        scope_hint="",
        as_of=as_of,
        identity=identity,
    )


class QueryService:
    def __init__(
        self,
        llm: BaseChatModel,
        embedding_client: HuggingFaceEmbeddings,
        column_qdrant_repository: ColumnQdrantRepository,
        metric_qdrant_repository: MetricQdrantRepository,
        value_es_repository: ValueEsRepository,
        meta_mysql_repository: MetaMysqlRepository,
        dw_mysql_repository: DWMysqlRepository,
        chat_repository: ChatRepository,
    ):
        self.llm = llm
        self.embedding_client = embedding_client
        self.column_qdrant_repository = column_qdrant_repository
        self.metric_qdrant_repository = metric_qdrant_repository
        self.value_es_repository = value_es_repository
        self.meta_mysql_repository = meta_mysql_repository
        self.dw_mysql_repository = dw_mysql_repository
        self.chat_repository = chat_repository

    async def query(
        self,
        query: str,
        thread_id: str,
        as_of: str | None = None,
        identity: Identity | None = None,
    ):
        """异步生成器：流式执行智能体查询，逐条产出 SSE 消息。

        thread_id 用于多轮对话记忆：同一会话共享历史，
        chat_history 从 MySQL chat 库读取（约束 S2），流结束后落库。
        """
        thread_id_ctx_var.set(thread_id)
        config = {"configurable": {"thread_id": thread_id}}
        started_at = time.perf_counter()

        # 捞取历史对话（从 chat 库读最近 N 轮），累积为 chat_history
        chat_history = await self._load_chat_history(thread_id)

        # 组装完整上下文（约束 P6：含 llm）
        context = DataAgentContext(
            llm=self.llm,
            embedding_client=self.embedding_client,
            column_qdrant_repository=self.column_qdrant_repository,
            metric_qdrant_repository=self.metric_qdrant_repository,
            value_es_repository=self.value_es_repository,
            meta_mysql_repository=self.meta_mysql_repository,
            dw_mysql_repository=self.dw_mysql_repository,
        )
        state = _build_state(query, chat_history, as_of, identity)

        stream = graph.astream(
            input=state, context=context, config=config, stream_mode="custom"
        )

        # 本轮三元组（sql / result / error），流式过程中记录，结束后落库
        sql_text = None
        result_rows = None
        error_text = None

        try:
            while True:
                try:
                    # 心跳：超过 _HEARTBEAT_INTERVAL 无 chunk 则发 SSE 注释行保持连接
                    chunk = await asyncio.wait_for(
                        stream.__anext__(), timeout=_HEARTBEAT_INTERVAL
                    )
                    if "sql" in chunk:
                        sql_text = chunk["sql"]
                    elif "result" in chunk:
                        result_rows = chunk["result"]
                    elif "error" in chunk:
                        error_text = chunk["error"]
                    yield _sse_data(chunk)
                except asyncio.TimeoutError:
                    # SSE 注释行（冒号开头），客户端忽略，仅用于保持 HTTP 连接活跃
                    yield ": ping\n\n"
                except StopAsyncIteration:
                    break
        except Exception as e:
            # 异常兜底（约束 P1/P2）：捕获一切异常，返回 error，绝不抛 500 断开连接
            logger.error("智能体查询异常：{}", str(e))
            error_text = str(e)
            yield _sse_data({"error": error_text})
            # 异常结束：先审计，再落库（约束 S2：失败轮次也落库）
            await self._audit_turn(config, identity, started_at, error_text)
            await self._persist_turn(
                thread_id, query, sql_text, result_rows, error_text
            )
        else:
            # 正常结束（while 循环 break 后）
            # 致命错误兜底：resolve_scope / inject_scope 只写 state 不发 SSE，
            # 这里读最终状态补发一次 error 事件（不推 result）。
            final_state = await graph.aget_state(config)
            values = (final_state.values or {}) if final_state else {}

            fatal = values.get("fatal_error")

            # 反问兜底（M1b-2 指标级）：filter_metric 全被剔时只写 clarify，
            # 图在此终止、不发 result；这里补发 clarify 帧（不推 error、不推 result）。
            # 判定条件已抽到 _clarify_payload，单测见 tests/test_clarify_push.py
            clarify_frame = _clarify_payload(values, error_text)
            if clarify_frame is not None:
                yield _sse_data(clarify_frame)

            if fatal and error_text is None:
                error_text = fatal
                yield _sse_data({"error": fatal})

            # 审计（在 SSE 收尾之后、落库之前）
            await self._audit_turn(config, identity, started_at, error_text)

            # 流关闭后落库（约束 S2）
            await self._persist_turn(
                thread_id, query, sql_text, result_rows, error_text
            )

    async def _audit_turn(self, config, identity, started_at, error_text) -> None:
        """按最终 state 记一条审计（M1b-1，tasks 4.1）。

        审计是旁路：读 state 失败或任何异常都不影响查询与落库。
        """
        try:
            final_state = await graph.aget_state(config)
            values = (final_state.values or {}) if final_state else {}
        except Exception as e:  # noqa: BLE001
            logger.warning("审计读取最终状态失败（已忽略）：{}", e)
            return

        ident = values.get("identity") or identity
        fatal = values.get("fatal_error")
        audit(
            user_id=str(ident["user_id"]) if ident else "<anonymous>",
            role=str(ident["role"]) if ident else "<none>",
            store_count=len(values.get("store_ids") or []),
            sql=values.get("sql"),
            outcome="rejected" if (fatal or error_text) else "ok",
            rejected_reason=values.get("rejected_reason") if fatal else None,
            duration_ms=int((time.perf_counter() - started_at) * 1000),
        )

    async def _load_chat_history(self, thread_id: str) -> list[dict]:
        """从 chat 库读取最近 _MAX_HISTORY 轮历史（query + sql），累积为 chat_history。

        约束 S2：chat_history 唯一来源是 MySQL，不再调用 graph.aget_state。
        """
        try:
            turns = await self.chat_repository.get_recent_turns(
                thread_id, _MAX_HISTORY
            )
            return [{"query": t.query, "sql": t.sql_text} for t in turns]
        except Exception as e:
            logger.warning("捞取历史对话失败（忽略，按单轮处理）：{}", str(e))
            return []

    async def _persist_turn(self, thread_id, query, sql, result, error):
        """流结束后落库（约束 S4：写库失败只记日志，不阻断响应）。"""
        try:
            await self.chat_repository.get_or_create_conversation(
                thread_id, (query or "未命名会话")[:20]
            )
            await self.chat_repository.add_turn(thread_id, query, sql, result, error)
            await self.chat_repository.session.commit()
        except Exception as e:
            logger.warning("会话落库失败（不影响响应）：{}", str(e))
            await self.chat_repository.session.rollback()
