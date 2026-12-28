"""图拓扑测试：不连任何真实依赖，把 18 节点从头跑到尾（graph-traversal-test）

从 `data-lx-agent/test_agent_mock.py` 迁入（2026-12-28）。

## 为什么在 `tests/` 而不是根目录

`pyproject.toml:37` 是 `testpaths = ["tests"]`，根目录脚本**默认收不到**。
原脚本在 `data-lx-agent/` 根目录待了三个多星期，2026-12-24 失效后没人发现：
`_make_state` 缺 `identity` → `resolve_scope` 直接 `fatal_error` → 零 stage 帧，
而 **263 条单测、8 条探针、42 条评测全部照旧全绿**。
搬进 `tests/` 后它自动进 pytest 计数，探针⑥ 会守着那个数。

## 这个文件守的是什么

不是「某个节点算得对不对」——那是各节点自己的单测。这里守的是**图的组装**：

    删掉 graph.py 里任意一条 add_edge → 本文件必须红

证据：反证时删 `add_edge("extract_keywords", "recall_metric")`，
本文件报「召回指标数据 未出现」，而其余 263 条单测全绿、8 条探针 PASS、
42 条评测也照常通过。**没有第二处会红。**

## 为什么用 `asyncio.run` 而不加 `pytest-asyncio`

`tests/` 已有 263 条、一直没引这个插件。为一个文件引入的代价是
`asyncio_mode` 的选择（strict/auto）会影响**全部**现存与将来的 async 测试。
包成同步函数零依赖、零配置，行为与显式运行完全一致（原脚本本来就是这么跑的）。

## 三处假件为什么必须长这样

摸底实测的三层失败，逐层都是契约：

1. 缺 `identity` → `resolve_scope:100` 直接 `fatal_error`，**在 `writer({"stage"})` 之前 return**（stage 推送在 :105，if 在 :99），所以一帧都不推
2. 假仓储缺 `fetch_store_ids` → `AttributeError` → `fatal_error: 辖域解析失败`
3. `execute_sql` 硬编码返回 `[{"ok": 1}]` → `resolve_org` 拿它当组织表解析 → `KeyError: 'org_name'`

⚠️ 第 3 条尤其值得记：`MockDWMysqlRepository` 原来是「什么都返回 `[{"ok": 1}]`」的
万能假件，`resolve_org` 加进来之后它就成了「返回错误形状」的假件。
**假件越万能，越容易在新节点接入时静默失效。**
"""

import asyncio
from typing import Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.nodes.correct_sql import MAX_SQL_RETRY
from app.agent.state import DataAgentState

# ==================== 常量 ====================

# 假身份：hq_admin 看全国，可见列含 cost（否则裁剪逻辑会改写结果集，
# 让「正常流转」这条测试多出一个与拓扑无关的变量）。
_FAKE_IDENTITY = {
    "user_id": "u-graph-traversal",
    "role": "hq_admin",
    "org_paths": ["/HQ/"],
    "visible_cols": ["public", "cost"],
}

# 组织树一行（列名照 `conf/meta_config_chain.yaml:dim_org` 的真实定义）。
# 必须含 `org_name`：`resolve_org` 的 `detect_org` 按名字在问句里匹配，
# 返回 `[{"ok": 1}]` 会 KeyError。
_ORG_ROWS = [
    {
        "org_id": "R01",
        "org_name": "华东",
        "org_type": "大区",
        "parent_id": "HQ",
        "path": "/HQ/R01/",
        "level": 2,
    },
]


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
    """Mock 数仓。

    `execute_sql` 必须**按 SQL 内容分支**：`resolve_org` 会真的拿它当组织表查
    （`SELECT org_id, org_name, ... FROM dim_org WHERE ...`），
    统一返回 `[{"ok": 1}]` 会让 `detect_org` 抛 `KeyError: 'org_name'`。
    """

    def __init__(self, validate_ok: bool = True):
        self.validate_ok = validate_ok

    async def get_db_info(self):
        return {"version": "8.0.36", "dialect": "mysql"}

    async def fetch_store_ids(self, org_paths):
        """`resolve_scope` 用它把 org_paths 解析成门店集合。"""
        return ["S00001"]

    async def validate_sql(self, sql):
        if not self.validate_ok:
            raise Exception("模拟 SQL 校验失败：表不存在")

    async def execute_sql(self, sql):
        # 组织树查询：返回真实列名结构，供 resolve_org.detect_org 匹配
        if "dim_org" in sql:
            return _ORG_ROWS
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
    """构造完整初始状态（约束 P6：全字段初始化）。

    照抄 `app/services/query_service.py:_build_state`（:217-245）。
    原脚本只给 14 个字段，缺的 `identity` 是致命的——`resolve_scope`
    在 `identity is None` 时**在推 stage 之前**就 return，所以图一帧都不推。

    `TypedDict` 不做运行时校验，所以「缺字段」本身不报错；
    报错的是后续对这些字段的**语义依赖**。宁可补齐，不留「碰巧不炸」的缺省。
    """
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
        as_of=None,
        identity=_FAKE_IDENTITY,
        access_plan=None,
        analysis_intent=None,
    )


def _collect(tag: str, llm: BaseChatModel, query: str, validate_ok: bool = True) -> list[dict]:
    """跑一遍图，收集全部 chunk（`stream_mode="custom"`）。

    每个测试用独立的 `thread_id`：`graph` 编译时挂了 `MemorySaver`，
    复用 thread_id 会让第二个测试读到前一个的状态（`retry_count` 等）。
    """

    async def _run() -> list[dict]:
        chunks: list[dict] = []
        async for chunk in graph.astream(
            input=_make_state(query),
            context=_make_context(llm, validate_ok=validate_ok),
            config={"configurable": {"thread_id": tag}},
            stream_mode="custom",
        ):
            chunks.append(chunk)
        return chunks

    return asyncio.run(_run())


# ==================== 测试 ====================


def test_normal_flow():
    """测试 1：正常流转（SQL 校验通过，一路跑到 execute_sql）。

    四条断言，其中第 4 条是本次新增：
    1. 有 stage 输出
    2. 末 stage 是「执行SQL并返回结果」（证明跑到了终点，不是半路 END）
    3. 有 result 输出
    4. **三路召回的 stage 各出现一次** —— 这是「三路并行」唯一的机器证据

    ⚠️ 第 4 条不能省成「merge_retrieved_info 到达即可」：
    `extract_keywords` 同时连三条边，删掉其中**一条**后另外两路仍会把
    `merge_retrieved_info` 触发，图照常跑完、result 照常有。
    只有逐个点名 stage 才能发现「少了一路」。
    """
    llm = ScriptedLLM(
        script={
            "字段语义扩展": '["订单金额", "销售额"]',
            "指标语义扩展": '["GMV"]',
            "取值语义扩展": '["华东"]',
            "候选表结构": "{}",
            "候选指标": "[]",
            "生成一条正确的": "好的，SQL如下：SELECT SUM(gmv) AS t FROM fact_order",
        }
    )

    chunks = _collect("graph-traversal-normal", llm, "查询华东区销售额", validate_ok=True)

    stages = [c.get("stage") for c in chunks if "stage" in c]
    results = [c for c in chunks if "result" in c]

    # ① 有 stage
    assert stages, "未输出任何 stage 进度"

    # ② 跑到终点
    assert stages[-1] == "执行SQL并返回结果", f"最终 stage 异常: {stages[-1]}"

    # ③ 有 result
    assert results, "未输出 result"

    # ④ 三路召回各一次（名字照各节点的 writer 实际字符串）
    for recall_stage in ("获取相关列信息", "召回指标数据", "获取字段实际取值"):
        assert recall_stage in stages, (
            f"三路召回缺一路：stage「{recall_stage}」未出现。\n"
            f"实际 stage 序列：{stages}\n"
            f"若恰好删了 graph.py 里 extract_keywords → 对应召回节点的边，"
            f"就是这条断言该抓的场景。"
        )


def test_retry_limit():
    """测试 2：L4 重试上限（validate 持续失败，correct_sql 触发 3 次后停止）。

    两条断言：
    1. `SQL修正` 出现次数 == `MAX_SQL_RETRY`（证明「循环了 3 次、不多不少」）
    2. 3 次之后 `state["error"]` 非空（证明错误没丢，留给服务层补帧）

    ⚠️ 第 2 条为什么不是「图必须推 error 帧」：
    实测本场景下 `流里的 error 帧数 = 0`——`validate_sql` 只写
    `state["error"]`，达到上限后 `decide_next_node` 返回 END，
    **图本身不推帧**。补帧是 `QueryService.query` 收尾逻辑的责任
    （`_cleanup` 认 `fatal_error` / `clarify` / `error` 三者），
    已由 `tests/test_silent_termination.py::test_retry_exhausted_emits_error_frame` 覆盖。

    把断言写成「图推 error 帧」会直接红——那是把**服务层的契约错记到图层**。
    本测试能证明的是：图把「可补帧的错误」完整留在了 state 里。

    ⚠️ 假 SQL 必须含 `fact_order`（`SCOPE_TABLES` 内的事实表）：
    原脚本用的是 `SELECT * FROM nonexistent_table`，不含任何事实表
    → `inject_scope` 报 `fatal_error: 无法定位需注入的门店维度表，拒绝执行`
    → **在 `validate_sql` 之前就 END，`correct_sql` 一次都不触发**。
    `inject_scope` 是 12-25 之后才插进 `generate_sql → validate_sql` 之间的，
    12-03 写原脚本时还没有这个节点，所以这个坑当时不存在。
    """
    llm = ScriptedLLM(
        script={
            "字段语义扩展": "[]",
            "指标语义扩展": "[]",
            "取值语义扩展": "[]",
            "候选表结构": "{}",
            "候选指标": "[]",
            "根据错误信息修正": "SELECT * FROM fact_order",
            "生成一条正确的": "SELECT * FROM fact_order",
        }
    )

    chunks = _collect("graph-traversal-retry", llm, "测试重试上限", validate_ok=False)

    correct_count = sum(1 for c in chunks if c.get("stage") == "SQL修正")

    # ① 循环次数恰好 == MAX_SQL_RETRY
    assert correct_count == MAX_SQL_RETRY, (
        f"应触发 {MAX_SQL_RETRY} 次 correct_sql，实际 {correct_count} 次"
    )

    # ② 错误留在 state 里（供服务层补帧），未被静默丢弃
    final = asyncio.run(
        graph.aget_state({"configurable": {"thread_id": "graph-traversal-retry"}})
    )
    assert final.values.get("error"), (
        "重试耗尽后 state['error'] 必须非空——服务层靠它补 error 帧，"
        "为空等于静默终止"
    )
