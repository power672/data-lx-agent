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
from app.repositories.mysql.chat.chat_repository import MISSING, ChatRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository

# SSE 心跳间隔（秒）：超过该时长无 chunk 输出则发送心跳
_HEARTBEAT_INTERVAL = 30

# 整次查询的总上限（秒）：单步不设上限（心跳只保活，不取消工作），
# 但整次查询必须有上限——否则一个卡死的步骤会占着连接不放。
_TOTAL_TIMEOUT = 180

# 总超时的对外文案。必须"有话说"：静默关闭是最坏的结果。
TIMEOUT_MESSAGE = "查询超时（超过 180 秒），请缩小问题范围后重试"

# 多轮对话记忆：仅保留最近 N 轮，控制 prompt 长度
_MAX_HISTORY = 5


def _sse_data(obj) -> str:
    """序列化 SSE 数据行（约束 P1：ensure_ascii=False 保留中文，default=str 兜底）。"""
    return f"data: {json.dumps(obj, ensure_ascii=False, default=str)}\n\n"


def _resolve_outcome(
    *,
    fatal: str | None,
    result_rows,
    clarify: str | None,
    error_text: str | None,
    timed_out: bool = False,
) -> str:
    """把一次请求的最终形态映射成有限枚举（审计用）。

    旧实现只有 `"rejected" if (fatal or error_text) else "ok"` 两种取值，
    于是「什么都没产出」也被记成 ok——监控面板永远全绿，这是 roadmap/16
    §一「审计说假话」那条。

    枚举（判定顺序即优先级）：
    - rejected  被拒绝（鉴权/辖域/写意图）。保留该值——它与 rejected_reason
                配对，换成 error 会丢掉"为什么拒"的类别
    - timeout   总超时
    - error     产出了 error（含校验重试耗尽）
    - clarify   产出了 clarify（反问），不出数也不算错
    - ok        产出了 result
    - empty     既无 result 也无 clarify 也无 error —— **不该发生，出现即为 bug**，
                说明还有一条静默路径没堵住（roadmap/16 §一列了三条）
    """
    if fatal:
        return "rejected"
    if timed_out:
        return "timeout"
    if error_text:
        return "error"
    if clarify:
        return "clarify"
    if result_rows is not None:
        return "ok"
    return "empty"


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
        access_plan=None,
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
        # 是否因总超时终止（影响审计 outcome 与 _clarify_payload 的判定）
        timed_out = False

        try:
            while True:
                # 心跳只保活，不取消工作。
                # 旧写法 asyncio.wait_for(anext()) 超时会 cancel 掉这一整步，
                # 图随之终止、流正常关闭，客户端看到"进度停住然后没了"。
                task = asyncio.ensure_future(stream.__anext__())
                try:
                    while True:
                        elapsed = time.perf_counter() - started_at
                        remaining = _TOTAL_TIMEOUT - elapsed
                        if remaining <= 0:
                            timed_out = True
                            break
                        # 等任务：谁先到都行——chunk 到了就处理，
                        # 心跳间隔到了就发一个注释行（不碰任务）。
                        done, _ = await asyncio.wait(
                            {task}, timeout=min(_HEARTBEAT_INTERVAL, remaining)
                        )
                        if done:
                            break
                        # SSE 注释行（冒号开头），客户端忽略，仅用于保持 HTTP 连接活跃
                        yield ": ping\n\n"
                    if timed_out:
                        # 超时必须有话说：静默关闭是最坏的结果。
                        yield _sse_data({"error": TIMEOUT_MESSAGE})
                        error_text = TIMEOUT_MESSAGE
                        break
                    chunk = task.result()
                except StopAsyncIteration:
                    break
                finally:
                    # 超时/被取消时任务还挂着：取消它，避免生成器悬空。
                    if not task.done():
                        task.cancel()

                if "sql" in chunk:
                    sql_text = chunk["sql"]
                elif "result" in chunk:
                    result_rows = chunk["result"]
                elif "error" in chunk:
                    error_text = chunk["error"]
                yield _sse_data(chunk)
        except Exception as e:
            # 异常兜底（约束 P1/P2）：捕获一切异常，返回 error，绝不抛 500 断开连接
            logger.error("智能体查询异常：{}", str(e))
            error_text = str(e)
            yield _sse_data({"error": error_text})
            # 异常结束：先落库再审计（约束 S2：失败轮次也落库）
            try:
                await self._persist_turn(
                    thread_id, query, sql_text, result_rows, error_text, identity
                )
            finally:
                # 审计放在落库之后：此时新会话已存在，thread_owner 可解析。
                # 用 finally 保证落库失败（S2 只记日志）时审计仍会写。
                await self._audit_turn(
                    config,
                    identity,
                    started_at,
                    error_text,
                    thread_id,
                    result_rows=result_rows,
                    timed_out=timed_out,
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
            elif values.get("error") and error_text is None:
                # validate_sql 校验失败到重试上限时，只写 state["error"] 不推帧
                # （见 graph.decide_next_node：retry_count >= MAX → END）。
                # 不补这一帧，客户端就是"进度停住然后没了"——这是确定性静默路径。
                error_text = values["error"]
                yield _sse_data({"error": error_text})

            # 流关闭后落库（约束 S2）
            try:
                await self._persist_turn(
                    thread_id, query, sql_text, result_rows, error_text, identity
                )
            finally:
                # 审计放在落库之后：此时新会话已存在，thread_owner 可解析。
                # 用 finally 保证落库失败（S2 只记日志）时审计仍会写。
                await self._audit_turn(
                    config,
                    identity,
                    started_at,
                    error_text,
                    thread_id,
                    result_rows=result_rows,
                    timed_out=timed_out,
                )

    async def _audit_turn(
        self,
        config,
        identity,
        started_at,
        error_text,
        thread_id=None,
        result_rows=None,
        timed_out=False,
    ) -> None:
        """按最终 state 记一条审计（M1b-1，tasks 4.1 / M1b-3，tasks 6.2）。

        审计是旁路：读 state 失败或任何异常都不影响查询与落库。

        M1b-3 起补两个字段：
        - thread_id：被访问的会话标识，用来把审计行与具体会话对上
        - thread_owner：该会话此刻的归属。**读的是库里的真实值，不是本次
          请求的身份**——hq 访问他人会话时二者不同，写成本次身份会让
          审计记录与事实相反，事后无法判断"谁看了谁的会话"。

        调用顺序：本方法在 `_persist_turn` **之后**执行（见两处 `try/finally`），
        因此新会话首轮也已落库、归属可解析。仍为 None 的两种情况：
        1) 落库失败（S2 只记日志不阻断）——会话确实没写进库，无归属可言；
        2) 落库成功但写入时未带 identity（遗留路径），owner_id 保持 NULL。
        两者都表示"审计时库里确实没有归属"，不是漏读。
        """
        try:
            final_state = await graph.aget_state(config)
            values = (final_state.values or {}) if final_state else {}
        except Exception as e:  # noqa: BLE001
            logger.warning("审计读取最终状态失败（已忽略）：{}", e)
            return

        thread_owner = await self._resolve_thread_owner(thread_id)

        ident = values.get("identity") or identity
        fatal = values.get("fatal_error")
        outcome = _resolve_outcome(
            fatal=fatal,
            result_rows=result_rows,
            clarify=values.get("clarify"),
            error_text=error_text,
            timed_out=timed_out,
        )
        # 出现 empty 就说明还有静默路径没堵住：这是 bug 信号，不能只是静默记一行。
        if outcome == "empty":
            logger.warning(
                "审计发现 empty 结局（既无 result / clarify / error）——仍有静默终止路径："
                "thread_id={} query={}",
                thread_id,
                values.get("query"),
            )
        audit(
            user_id=str(ident["user_id"]) if ident else "<anonymous>",
            role=str(ident["role"]) if ident else "<none>",
            store_count=len(values.get("store_ids") or []),
            sql=values.get("sql"),
            outcome=outcome,
            rejected_reason=values.get("rejected_reason") if fatal else None,
            duration_ms=int((time.perf_counter() - started_at) * 1000),
            thread_id=thread_id,
            thread_owner=thread_owner,
        )

    async def _resolve_thread_owner(self, thread_id: str | None) -> str | None:
        """查会话归属，供审计使用（旁路：查不到就返回 None，绝不抛出）。

        MISSING 哨兵映射为 None：会话不存在时"归属"就是没有，
        把哨兵字符串直接写进审计会让它看起来像一个用户 ID。
        """
        if not thread_id:
            return None
        try:
            owner = await self.chat_repository.get_conversation_owner(thread_id)
        except Exception as e:  # noqa: BLE001
            logger.warning("审计查询会话归属失败（已忽略）：{}", e)
            return None
        return None if owner == MISSING else owner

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

    async def _persist_turn(self, thread_id, query, sql, result, error, identity=None):
        """流结束后落库（约束 S4：写库失败只记日志，不阻断响应）。

        归属写入（M1b-3，tasks 6.1 / 6.2）：新会话落库时同时写入
        owner_id 与 org_path_snapshot（创建时的辖域快照，供审计回溯）。

        只对「新建的会话」生效：get_or_create_conversation 命中已存在会话时
        不覆盖其 owner_id（见 chat_repository 同名方法），因此这里多传两个参数
        不会把别人的会话改成自己的——它连写都不会写。

        首次写入才认领，且不自动认领历史 NULL 数据：认领只发生在
        「会话由本次请求创建」这一种情形下，任何知道 thread_id 的人
        都无法把一条已有的无主会话占为己有。
        """
        owner_id = identity["user_id"] if identity else None
        # 空列表 join 得 ""，与 None 区分："" 表示"记录了但辖域为空"，
        # None 表示"未记录"（加列前的历史数据）。语义不可合并。
        # 用 get(...) or [] 而非直接下标：identity 可能由测试替身注入，
        # 不保证一定带齐字段；缺字段时退化为"未记录"比抛 TypeError 更安全。
        org_path_snapshot = ",".join(identity.get("org_paths") or []) if identity else None
        try:
            await self.chat_repository.get_or_create_conversation(
                thread_id,
                (query or "未命名会话")[:20],
                owner_id=owner_id,
                org_path_snapshot=org_path_snapshot,
            )
            await self.chat_repository.add_turn(thread_id, query, sql, result, error)
            await self.chat_repository.session.commit()
        except Exception as e:
            logger.warning("会话落库失败（不影响响应）：{}", str(e))
            await self.chat_repository.session.rollback()
