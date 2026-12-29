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

# ── 落库失败计数（T2b）─────────────────────────────────────────────────────
# 为什么需要它：写入契约要求「写库失败只记日志，不影响 SSE」，这条契约是对的
# ——落库失败不该打断用户已看到的答案。但它有个副作用：**失败只留在日志里**。
# 2026-12-25 就真出过一次：`add_turn` 加了 `clarify_json=` 之后若干假件签名没
# 跟上，落库每次都抛 TypeError，被吞成一行 WARNING，而评测 40/41、单测全绿，
# 「落库」一次都没成功。⑦ 守卫只防得住「签名漂移」这一类；DB 不可用、表结构
# 漂移、列名改动仍会静默。
#
# 所以加一个进程内计数，让「这一轮会话是空的」这件事有个可被读走的数字。
# 它**不改变任何判定**：不做 FAIL、不抛异常、不改门禁。只是把原来只存在于
# 日志里的事实搬到评测摘要里，让它必须被看见。
#
# 为什么是模块级 int 而不是实例属性：QueryService 每个请求新建一个实例
# （见 dependencies.py 的 yield 依赖），实例属性会随请求消失，汇总无从谈起。
# 进程级计数正好对应「一个进程跑一轮评测/一次服务」这个口径。
# 并发下 `+= 1` 不是原子操作，可能丢计数——接受：这个数字用于「是否有问题」
# 的判断（0 vs 非 0），不用于精确计费；真要精确该上 metrics 而不是 int。
_PERSIST_FAILURES = 0


def get_persist_failures() -> int:
    """读本轮进程内的落库失败次数（只读）。

    供 `eval/run_eval.py` 的摘要与测试使用。用函数暴露而不是让调用方直接
    读模块变量：模块变量一旦被外部改写，这个数就不再代表事实。
    """
    return _PERSIST_FAILURES


def reset_persist_failures() -> None:
    """清零计数。给测试与「同一进程里连跑多轮评测」用。"""
    global _PERSIST_FAILURES
    _PERSIST_FAILURES = 0


def _count_persist_failure() -> int:
    """落库失败 +1，返回累加后的值（仅供日志与测试断言）。"""
    global _PERSIST_FAILURES
    _PERSIST_FAILURES += 1
    return _PERSIST_FAILURES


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
    disconnected: bool = False,
) -> str:
    """把一次请求的最终形态映射成有限枚举（审计用）。

    旧实现只有 `"rejected" if (fatal or error_text) else "ok"` 两种取值，
    于是「什么都没产出」也被记成 ok——监控面板永远全绿，这是 roadmap/16
    §一「审计说假话」那条。

    枚举（判定顺序即优先级）：
    - rejected     被拒绝（鉴权/辖域/写意图）。保留该值——它与 rejected_reason
                   配对，换成 error 会丢掉"为什么拒"的类别
    - timeout      总超时
    - error        产出了 error（含校验重试耗尽）
    - clarify      产出了 clarify（反问），不出数也不算错
    - ok           产出了 result
    - disconnected 客户端断开且**没有**任何结论（无 result/clarify/error）——
                   第 7 种，session-write-contract 新增
    - empty        既无 result 也无 clarify 也无 error —— **不该发生，出现即为 bug**，
                   说明还有一条静默路径没堵住（roadmap/16 §一列了三条）

    ⚠️ 为什么 disconnected 排在 ok/clarify 之后而不是排最前：
    **断开时如果已经有结论，那一轮的结局就是那个结论**。用户在出数之后关掉
    页面，这一轮仍然「答完了」，记成 disconnected 会把一次成功查询误标成中断。
    disconnected 专指「跑到一半、什么都没有就断了」这一种。

    ⚠️ 与 timeout 的分工：timeout 是**服务端**到点（180s），有 error 帧，
    该轮要落 chat_turn（error_text 有值）；disconnected 是**客户端**走了，
    服务端没机会说话。两者在 except 分支里靠异常类型区分（见 query()），
    不靠 timed_out 标志——timed_out 只由服务端计时器置位。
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
    if disconnected:
        # 只有「什么都没产出」时才归到 disconnected：
        # 有结论的轮次已经在上面返回了它们的真实结局。
        return "disconnected"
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


def _should_persist_turn(*, sql, error, clarify, disconnected: bool) -> bool:
    """这一轮该不该写进 `chat_turn`（session-write-contract 一）。

    基线写入契约（`conversation-storage/spec.md`）：
    「客户端断开且既无 sql 也无 error 时不写」。
    原实现无条件写，于是跑一半就断开的轮次会留下 query + 三个 NULL 的空记录。

    抽成独立纯函数的理由有两个，都不是"为了好看"：
    1. 它是本变更唯一一条**行为条件**，必须能被单独观测——埋在 async 生成器
       里只能靠跑完整个图来验证，而跑完整个图恰恰拿不到"断开"这个场景。
    2. 反证（tests/test_session_write.py ⑥）要能精确地把「不写」这一条去掉，
       让测试变红。函数在手，去掉判断就是改一行 return True；
       逻辑内联时，"去掉条件"意味着删掉一个 if 块，容易连别的行为一起改掉，
       红是红了，但红的原因说不清。

    ⚠️ **不写 chat_turn ≠ 不审计**：本函数只管会话表。断开的轮次仍由
    `_audit_turn` 记 `outcome="disconnected"` + `rejected_reason="client_disconnect"`。
    会话表不写是因为「没有内容可记」，审计不能少是因为「发生了一次访问」。

    判定口径（满足任一即写）：
      · sql      —— 出过 SQL，这一轮有可回放的内容
      · error    —— 出过 error 帧（fatal_error 也会进 error，故覆盖 rejected）
      · clarify  —— 反问也是一种结论，是这一轮的答复
    `outcome == rejected` 不再单独判断：它有 fatal_error，必然落进 error 一支。
    同一个判断只留一个来源，免得口径分叉。
    """
    has_outcome = bool(sql) or bool(error) or bool(clarify)
    if disconnected and not has_outcome:
        return False
    return True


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
        except (GeneratorExit, asyncio.CancelledError):
            # ── 客户端断开 / 任务被取消 ────────────────────────────────────
            # 为什么必须单独一支：`GeneratorExit` 继承 `BaseException`，
            # **`except Exception` 抓不到**（实测见
            # openspec/changes/session-write-contract/proposal.md）。
            # 于是断开时 `except Exception` 与 `else` 都不进，直接落到 finally——
            # 既不落 chat_turn，也不写审计行。这就是「客户端断连不落库不审计」。
            #
            # 判定「客户端断开」的依据（实测三类异常，详见 proposal）：
            #   · GeneratorExit        —— 流被 aclose()：客户端断开，ASGI 取消响应
            #   · CancelledError       —— 任务被 cancel：同上，或被外层取消
            #   · 二者都带 __context__ 里的原始信号，都是 BaseException 的子类
            # **不能用 `stream.closed` 判定**：graph.astream() 返回的是纯
            # `builtins.async_generator`，没有 `.closed` 属性（实测
            # `hasattr(stream, 'closed')` 为 False）。归档里记的
            # `stream.closed=False` 不能直接照用。
            #
            # 服务端超时走的是**另一条路径**（`timed_out` 置位 + break），
            # 不抛异常、不会到这里——所以两者不会混淆。
            #
            # ⚠️ 这里**必须** re-raise：吞掉 GeneratorExit 会让 `aclose()` 报
            # `RuntimeError: async generator ignored GeneratorExit`（实测）。
            #
            # 唯一的边界重叠：超时已置位，但客户端恰好在「yield 超时 error 帧」
            # 那一刻断开。此时 error_text 还没赋上值，而这一轮的事实是
            # 「服务端到点了」而不是「客户端提前走了」。按 timeout 记账并补上
            # error_text，否则 chat_turn 会缺这一轮的错误原因、审计也会把
            # 一次超时误标成中断。
            if timed_out and error_text is None:
                error_text = TIMEOUT_MESSAGE
            disconnected = not timed_out
            try:
                # 断开时也把三层收尾做全：底层流要关（否则连接不释放）、
                # 会话要有记录、审计要有一行。
                # 用 shield：CancelledError 场景下本协程已被取消，
                # 不加 shield 的 await 会在第一个挂起点立刻再抛 CancelledError，
                # 这些收尾就一行都执行不到（实测）。
                await asyncio.shield(self._cleanup_on_disconnect(
                    stream, thread_id, query, sql_text, result_rows,
                    error_text, identity, config, started_at, timed_out,
                    disconnected,
                ))
            except (asyncio.CancelledError, GeneratorExit):
                # 清理期间再次被取消：不能让它盖掉原始异常，也不能吞掉原始
                # 异常的类型——直接放过，由下面的 raise 重抛原始异常。
                pass
            except Exception as e:  # noqa: BLE001
                # 清理自身失败绝不能把断开的正常路径变成崩溃
                logger.warning("断开清理失败（已忽略）：{}", e)
            raise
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
            # clarify 一并落库（session-write-contract ③）：反问是这一轮的结论，
            # 不落的话刷新后只剩进度条。载荷取自同一个 clarify_frame，不再从
            # values 二次拼装——两处拼装迟早会长成两种形状。
            clarify_msg = None
            clarify_dropped = None
            if clarify_frame is not None:
                clarify_msg = clarify_frame["clarify"]["message"]
                clarify_dropped = clarify_frame["clarify"]["dropped"]
            try:
                await self._persist_turn(
                    thread_id, query, sql_text, result_rows, error_text, identity,
                    clarify=clarify_msg,
                    dropped=clarify_dropped,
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

    async def _cleanup_on_disconnect(
        self,
        stream,
        thread_id,
        query,
        sql_text,
        result_rows,
        error_text,
        identity,
        config,
        started_at,
        timed_out,
        disconnected=True,
    ) -> None:
        """断流（客户端断开或超时取消）后的收尾：关流 → 落库（有条件）→ 审计（无条件）。

        抽成独立方法的理由：这段逻辑要在 `GeneratorExit` / `CancelledError`
        的 except 分支里跑，而那里**不能 yield**（生成器已在关闭中，再 yield
        会触发 `RuntimeError: async generator ignored GeneratorExit`）。
        把它做成普通协程，就能被 `asyncio.shield` 保护，也才好写单测。

        `disconnected=False` 只出现在「超时已置位、又在 yield 那一刻被断开」
        的边界上：那一轮的事实是服务端到点，审计记 timeout 才准确。

        三件事的顺序不能换：
        1. 先 `stream.aclose()` —— 底层图还在跑的话，先把它的生成器关掉，
           否则真实环境下连接不会立刻释放（12-24 探针已记：代码只 cancel 了
           `__anext__` 的 future，没关 stream 本身）。
        2. 再落库 —— `_persist_turn` 自己判断这一轮该不该写（有 sql/error/
           clarify 就写，什么都没有就不写）。**断开不等于不写**：在出数之后
           断开，这一轮是有效的。
        3. 最后审计 —— 无条件写一行。`disconnected=True` 时 outcome 记
           `disconnected`、reason 记 `client_disconnect`。会话表可以不写，
           审计不能少。
        """
        # 1. 关底层流。aclose 对已关闭的生成器是幂等的，重复调无害。
        try:
            await stream.aclose()
        except Exception as e:  # noqa: BLE001
            logger.warning("断开时关闭底层流失败（已忽略）：{}", e)

        # 2. 落库（条件在 _persist_turn 内部）
        try:
            await self._persist_turn(
                thread_id, query, sql_text, result_rows, error_text, identity,
                disconnected=disconnected,
            )
        except Exception as e:  # noqa: BLE001
            # _persist_turn 自身已 try/except，这里只兜"连它自己都崩了"的极端情况
            logger.warning("断开时落库失败（已忽略）：{}", e)

        # 3. 审计（无条件）。标注 client_disconnect，与 timeout 区分开：
        #    timeout 是服务端到点（有 error 帧、会写 chat_turn），
        #    client_disconnect 是客户端走了（服务端没机会说话）。
        try:
            await self._audit_turn(
                config,
                identity,
                started_at,
                error_text,
                thread_id,
                result_rows=result_rows,
                timed_out=timed_out,
                disconnected=disconnected,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("断开时审计失败（已忽略）：{}", e)

    async def _audit_turn(
        self,
        config,
        identity,
        started_at,
        error_text,
        thread_id=None,
        result_rows=None,
        timed_out=False,
        disconnected=False,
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
            disconnected=disconnected,
        )
        # 出现 empty 就说明还有静默路径没堵住：这是 bug 信号，不能只是静默记一行。
        if outcome == "empty":
            logger.warning(
                "审计发现 empty 结局（既无 result / clarify / error）——仍有静默终止路径："
                "thread_id={} query={}",
                thread_id,
                values.get("query"),
            )
        # rejected_reason 的优先级：断开 > 致命拒绝。
        # 断开时 fatal 通常是 None（客户端先走了），所以两者一般不冲突；
        # 万一冲突，记 client_disconnect 更贴近事实——是客户端先中断了这次访问。
        if disconnected:
            rejected_reason = "client_disconnect"
        else:
            rejected_reason = values.get("rejected_reason") if fatal else None
        audit(
            user_id=str(ident["user_id"]) if ident else "<anonymous>",
            role=str(ident["role"]) if ident else "<none>",
            store_count=len(values.get("store_ids") or []),
            sql=values.get("sql"),
            outcome=outcome,
            rejected_reason=rejected_reason,
            duration_ms=int((time.perf_counter() - started_at) * 1000),
            thread_id=thread_id,
            thread_owner=thread_owner,
            # 结果层不变量命中（result-invariants）：**只附带，不改 outcome**。
            # 放在这里而不是 outcome 一支，是因为它和「这一轮成功与否」正交——
            # 「单分组占比 100%」可能是完全正确的答案。
            result_warnings=values.get("result_warnings"),
            # 降级原因码（llm-node-timeouts）：同样**只附带，不改 outcome**。
            # filter_table 超时后选了「不剪表」继续跑，这一轮是正常的；
            # 把它记成失败会让本来正确的答案在审计里显形为异常。
            degraded=values.get("degraded"),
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

    async def _persist_turn(
        self,
        thread_id,
        query,
        sql,
        result,
        error,
        identity=None,
        clarify=None,
        dropped=None,
        disconnected=False,
    ):
        """流结束后落库（约束 S4：写库失败只记日志，不阻断响应）。

        归属写入（M1b-3，tasks 6.1 / 6.2）：新会话落库时同时写入
        owner_id 与 org_path_snapshot（创建时的辖域快照，供审计回溯）。

        只对「新建的会话」生效：get_or_create_conversation 命中已存在会话时
        不覆盖其 owner_id（见 chat_repository 同名方法），因此这里多传两个参数
        不会把别人的会话改成自己的——它连写都不会写。

        首次写入才认领，且不自动认领历史 NULL 数据：认领只发生在
        「会话由本次请求创建」这一种情形下，任何知道 thread_id 的人
        都无法把一条已有的无主会话占为己有。

        ── 写入条件（session-write-contract）──────────────────────────────
        基线 `conversation-storage/spec.md` 的写入契约要求：
        「客户端断开且既无 sql 也无 error 时不写」。原实现是**无条件写**，
        于是跑了一半就断开的轮次会留下一条 query + 三个 NULL 的空记录。

        现在改为有条件：满足任一即写，否则跳过——
          · 本轮产出了 sql
          · 本轮产出了 error 帧
          · 本轮产出了 clarify（反问也是一种结论）
        其余情况（客户端在什么都没产出时断开）不写。
        `outcome == rejected` 不单列：它有 fatal_error，fatal_error 会进 error_text，
        故「有 error」已经覆盖了被拒绝的轮次。同一个判断只留一个来源。

        ⚠️ **不写 chat_turn ≠ 不审计**。断开的轮次仍由 `_audit_turn` 记
        `outcome="disconnected"` + `rejected_reason="client_disconnect"`。
        会话表不写是因为「没有内容可记」，审计不能少是因为「发生了一次访问」。
        这是契约两侧的要求，不能只做一半。

        ⚠️ `clarify_json` **只写本轮新增的行，不回填历史 NULL**：
        旧轮次的 clarify 从来没有被记过，事后无法还原（state 已丢），
        给它们填 `null` 与留 NULL 是同一件事，回填只会制造「曾经记过」的错觉。
        """
        # ── 该不该写这一轮 ──
        # 判定在 `_should_persist_turn`（纯函数，可单测、可被反证精确打洞）。
        # 注意 `rejected` 用 error 传进来时不区分：fatal_error 会进 error_text，
        # 故「有 error」已经覆盖了被拒绝的轮次。这里不再单独收 outcome 参数，
        # 免得同一个判断有两个来源（口径分叉的经典起点）。
        if not _should_persist_turn(
            sql=sql, error=error, clarify=clarify, disconnected=disconnected
        ):
            # 客户端断开 + 什么都没产出 → 不写（基线「空轮次不写」）
            logger.info(
                "客户端断开且本轮无 sql/error/clarify，跳过落库：thread_id={}", thread_id
            )
            return

        owner_id = identity["user_id"] if identity else None
        # 空列表 join 得 ""，与 None 区分："" 表示"记录了但辖域为空"，
        # None 表示"未记录"（加列前的历史数据）。语义不可合并。
        # 用 get(...) or [] 而非直接下标：identity 可能由测试替身注入，
        # 不保证一定带齐字段；缺字段时退化为"未记录"比抛 TypeError 更安全。
        org_path_snapshot = ",".join(identity.get("org_paths") or []) if identity else None
        # clarify 载荷：{"message": ..., "dropped": [...]}，与 `_clarify_payload`
        # 推给前端的结构**逐字一致**——两处不能有两种形状，否则刷新前后渲染不同。
        clarify_json = None
        if clarify:
            clarify_json = json.dumps(
                {"message": clarify, "dropped": list(dropped or [])},
                ensure_ascii=False,
                default=str,
            )
        try:
            await self.chat_repository.get_or_create_conversation(
                thread_id,
                (query or "未命名会话")[:20],
                owner_id=owner_id,
                org_path_snapshot=org_path_snapshot,
            )
            await self.chat_repository.add_turn(
                thread_id, query, sql, result, error, clarify_json=clarify_json
            )
            await self.chat_repository.session.commit()
        except Exception as e:
            # 契约：写库失败只记日志，不影响 SSE（下面 rollback 也不抛）。
            # 计数是为了让「失败」在评测摘要里有一个数字可读——
            # 注意 logger.warning 保留原样，计数只是**附加**信息。
            n_fail = _count_persist_failure()
            logger.warning(
                "会话落库失败（不影响响应，本进程累计 {} 次）：{}", n_fail, str(e)
            )
            await self.chat_repository.session.rollback()
