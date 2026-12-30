"""`retrieval-contract` 三条 UNMAPPED 的行为级验证（retrieval-contract-tests，2026-12-30）

基线：`openspec/specs/retrieval-contract/spec.md`，本次覆盖三条（均已由 UNMAPPED 抬成 MAPPED）：

  A. `融合规则 [L1]`（spec.md:47-58）
     · 字段按 column id 去重，保留先到者；examples 取并集、不重复追加
     · 指标按 metric name 去重（实现上按 payload["id"] 去重；id == name 是建库约定，
       见 `app/services/meta_knowledge_service.py:278` 与 `:341`）
     · 取值按 (column_id, value) 去重（实现上按 payload["id"] 去重；
       id = f"{column_id}.{value}" 是建库约定，见 `meta_knowledge_service.py:253`）
     · 三路结果落在 retrieved_columns / retrieved_metrics / retrieved_values，
       互不覆盖

  B. `三路缺一不可 [L0]`（spec.md:29-45）
     · 三个节点各自：search 抛异常 → 节点**不抛**、返回空 list、
       推 stage「<路由>召回失败，已跳过」、**并且真的记 warning 日志**
     · 「另两路照常返回」：一路挂掉，另两路仍产出结果
     · 图级：跑 graph.astream，三路 stage 仍在（失败的那条连同「…召回失败，已跳过」），
       末 stage 仍是「执行SQL并返回结果」——整轮不失败

     ⚠️ **只断言「降级可见 + 另两路照常 + 整轮跑完」。**
        baseline 第一句「缺任意一路都不构成完整召回」**没有可判定的 outcome**
        （没有「缺一路就拒绝」的契约，实现是 graceful degradation，见「异常隔离约定」）。
        本条测的是「**降级不静默**」；「不构成完整召回」只是措辞，无对应 outcome。
        这件事也写进了 `spec_verifiers.yaml` 的 note。

  C. `三路召回参数（当前值） [L1]`（spec.md:12-27）
     · 三处 search 的默认值 == spec.md 表格值（**从 spec 解析，不硬编码**）
     · 三个 recall 节点调 search() 不传参（吃默认；AST 断言）
     · 多关键词并集上限：n 个关键词各 limit 条互不重复 → 结果 ≤ n × limit

     ⚠️ **partial**：机械判据 = Test（当前值一致 + 默认值被用上 + 并集上限）；
        而「参数漂移可追溯 / 改动须走变更规则 / 附三轮评测结果」属于 Inspection
        （提交纪律），不在判据内，也没有被测成「已覆盖」。

── 为什么这三条以前是 UNMAPPED（旧反对意见，见 spec_verifiers.yaml 旧块注释）──
  · 三路召回参数：file_contains 只能锁三个值里的一个，且「漂移可追溯」是流程
  · 三路缺一不可：`召回失败，已跳过` 是纯字面，没做过「一路挂掉另两路照常」的注入
  · 融合规则：三路互不覆盖需要能同时喂三路的集成测试
本文件用行为级断言（而非字面 grep）正面回答，并逐条配反证。

── 反证（逐个注入验证测试真的会红，均已实跑）──
  A1 字段去重改后到覆盖（`map[id] = payload` 去掉 if）→ A1 红
  A2 examples 追加去掉 `if ... not in ...` → A2 红
  A3 指标去重改后到覆盖 → A3 红
  A4 取值去重改后到覆盖 → A4 红
  B  删 try/except → 节点级抛异常，图级断流 → B 红
     只删 writer(...) 或只删 logger.warning → 各自的断言红（两处分开断言）
  C1 改一处默认值（如 ColumnQdrantRepository.search limit 5→10）→ C1 红
  C2 给某个调用加 limit=10 → C2 红

全部不连 Qdrant / ES / embedding 服务（纯假件）。
"""

import ast
import asyncio
import inspect
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from loguru import logger as loguru_logger

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC_FILE = REPO_ROOT / "openspec" / "specs" / "retrieval-contract" / "spec.md"

from app.core.log import logger as app_logger  # noqa: E402,F401 （确保 handler 已装好再挂捕获）
from app.agent.nodes import merge_retrieved_info as merge_mod  # noqa: E402
from app.agent.nodes import recall_column as rc_mod  # noqa: E402
from app.agent.nodes import recall_metric as rm_mod  # noqa: E402
from app.agent.nodes import recall_value as rv_mod  # noqa: E402
from app.repositories.qdrant.column_qdrant_repository import (  # noqa: E402
    ColumnQdrantRepository,
)
from app.repositories.qdrant.metric_qdrant_repository import (  # noqa: E402
    MetricQdrantRepository,
)
from app.repositories.es.value_es_repository import ValueEsRepository  # noqa: E402

_IDENTITY_HQ = {
    "user_id": "u-retrieval",
    "role": "hq_admin",
    "org_paths": ["/HQ/"],
    "visible_cols": ["public", "cost"],
}


# ===========================================================================
# 公共假件（不连任何外部服务）
# ===========================================================================


class _FakeWriter:
    def __init__(self):
        self.events = []

    def __call__(self, obj):
        self.events.append(obj)


class _FakeRuntime:
    def __init__(self, context=None):
        self.stream_writer = _FakeWriter()
        self.context = context or {}


class _FakeChain:
    """关键词扩展链终点：固定返回空列表（不扩词，只用 state.keywords）。"""

    async def ainvoke(self, _inputs):
        return []


class _FakeLlm:
    def __or__(self, other):
        return _FakeChain()


class _FakePrompt:
    """`prompt | llm | JsonOutputParser()` 全链短路。"""

    def __or__(self, other):
        return other


class _FakeEmbedding:
    async def aembed_query(self, _text):
        return [0.0]


class _ExplodingSearchRepo:
    """search 一被调就抛——模拟「这一路挂了」。"""

    def __init__(self, msg="模拟一路不可用"):
        self.msg = msg

    async def search(self, *args, **kwargs):
        raise RuntimeError(self.msg)


class _FixedSearchRepo:
    """每次 search 返回同一批 payload。"""

    def __init__(self, payloads):
        self._payloads = list(payloads)

    async def search(self, *args, **kwargs):
        return list(self._payloads)


class _PerCallSearchRepo:
    """每次 search 返回不同的一批 payload（用于多关键词并集上限）。"""

    def __init__(self, make_batch):
        self._make_batch = make_batch
        self.calls = 0

    async def search(self, *args, **kwargs):
        batch = self._make_batch(self.calls)
        self.calls += 1
        return batch


def _column(cid, name, desc="字段说明", examples=None, table_id=None):
    return {
        "id": cid,
        "name": name,
        "type": "decimal",
        "role": "dimension",
        "examples": list(examples or []),
        "description": desc,
        "alias": [name],
        "table_id": table_id or cid.split(".")[0],
    }


def _value(vid, column_id, column_name, value):
    return {
        "id": vid,
        "value": value,
        "type": "string",
        "column_id": column_id,
        "column_name": column_name,
        "table_id": column_id.split(".")[0],
        "table_name": column_id.split(".")[0],
    }


def _metric(mid, name, desc="指标说明"):
    return {
        "id": mid,
        "name": name,
        "description": desc,
        "relevant_columns": [],
        "alias": [name],
    }


def _short_circuit_prompts(monkeypatch, modules):
    for m in modules:
        monkeypatch.setattr(m, "PromptTemplate", lambda **kw: _FakePrompt())


def _run_column(state, context, runtime=None):
    runtime = runtime or _FakeRuntime(context)
    return asyncio.run(rc_mod.recall_column(state, runtime))


def _run_metric(state, context, runtime=None):
    runtime = runtime or _FakeRuntime(context)
    return asyncio.run(rm_mod.recall_metric(state, runtime))


def _run_value(state, context, runtime=None):
    runtime = runtime or _FakeRuntime(context)
    return asyncio.run(rv_mod.recall_value(state, runtime))


def _recall_state(keywords):
    return {
        "query": "2026 年 11 月华东销售额是多少",
        "keywords": list(keywords),
        "identity": _IDENTITY_HQ,
    }


@contextmanager
def _capture_warnings():
    """捕获 loguru 的 WARNING 及以上记录：返回 [(level_name, message), ...]。

    先 import `app.core.log`（文件顶部已做）再挂 handler：它的 `logger.remove()`
    在 import 时执行，若先挂 handler 会被它删掉，日志捕获会静默变空。
    """
    records: list[tuple[str, str]] = []
    handler_id = loguru_logger.add(
        lambda m: records.append((m.record["level"].name, m.record["message"])),
        level="WARNING",
    )
    try:
        yield records
    finally:
        loguru_logger.remove(handler_id)


# ===========================================================================
# A. 融合规则 [L1]
# ===========================================================================


def test_field_dedup_keeps_first_arrival(monkeypatch):
    """A1：字段按 column id 去重，**保留先到者**。

    断言顺序两件：
      ① 同一条 keyword 的返回列表里出现两次同 id（描述不同）→ 只留第一条；
      ② 两个 keyword 都返回同一个 id → 结果仍只有 1 条（跨 keyword 去重生效）。
    实现落点：`recall_column.py:60-67`（`if column_id not in map: map[column_id] = payload`）。
    """
    _short_circuit_prompts(monkeypatch, [rc_mod])
    first = _column("dws_store_day.gmv", "gmv", desc="先到者")
    second = _column("dws_store_day.gmv", "gmv", desc="后到者")

    # ① 单 keyword 内顺序确定：保留先到者
    delta = _run_column(
        _recall_state(["华东"]),
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "column_qdrant_repository": _FixedSearchRepo([first, second]),
        },
    )
    assert [c["id"] for c in delta["retrieved_columns"]] == ["dws_store_day.gmv"], (
        f"同 id 应去重为 1 条，实际 {[c['id'] for c in delta['retrieved_columns']]}"
    )
    assert delta["retrieved_columns"][0]["description"] == "先到者", (
        f"去重必须保留先到者（第一条），实际保留了 {delta['retrieved_columns'][0]['description']!r}"
    )

    # ② 跨 keyword：两个 keyword 各返回同一 id（描述不同）→ 仍只有 1 条
    cross = _column("dws_store_day.gmv", "gmv", desc="另一 keyword 的描述")
    delta2 = _run_column(
        _recall_state(["华东", "华南"]),
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "column_qdrant_repository": _PerCallSearchRepo(
                lambda i: [first] if i % 2 == 0 else [cross]
            ),
        },
    )
    assert len(delta2["retrieved_columns"]) == 1, (
        f"跨 keyword 同 id 应去重为 1 条，实际 {len(delta2['retrieved_columns'])} 条"
    )
    assert delta2["retrieved_columns"][0]["description"] in {"先到者", "另一 keyword 的描述"}


def test_field_examples_union_without_duplicates(monkeypatch):
    """A2：同字段的 examples 取**并集**，不重复追加。

    落点：`merge_retrieved_info.py:96-104`——
    取值里同一列多次出现时，已存在的 example 不再 append。
    输入：列 examples 已有「华东」，取值侧又来了「华东」「华南」「华南」→ 并集 = ["华东", "华南"]。
    """
    class _Meta:
        async def get_column_info_by_id(self, cid):
            return None

        async def get_key_column_by_table_id(self, table_id):
            return []

        async def get_table_info_by_id(self, table_id):
            return type(
                "_TableRow",
                (),
                {"name": table_id, "role": "fact", "description": "dws_store_day 表"},
            )()

    state = {
        "retrieved_columns": [
            _column("dws_store_day.gmv", "gmv", examples=["华东"], table_id="dws_store_day")
        ],
        "retrieved_values": [
            _value("dws_store_day.gmv.华东", "dws_store_day.gmv", "gmv", "华东"),
            _value("dws_store_day.gmv.华南", "dws_store_day.gmv", "gmv", "华南"),
            _value("dws_store_day.gmv.华南", "dws_store_day.gmv", "gmv", "华南"),
        ],
        "retrieved_metrics": [],
        "identity": _IDENTITY_HQ,
    }
    result = asyncio.run(merge_retrieved_info_runner(state, _Meta()))

    columns = [c for t in result["table_infos"] for c in t["columns"]]
    gmv = next(c for c in columns if c["name"] == "gmv")
    assert gmv["examples"] == ["华东", "华南"], (
        f"examples 应为去重后的并集 ['华东','华南']，实际 {gmv['examples']}"
    )
    assert gmv["examples"].count("华南") == 1, "同一 example 不得重复追加"


async def merge_retrieved_info_runner(state, meta_repo):
    """薄封装：构造 FakeRuntime 后 await 节点。"""
    return await merge_mod.merge_retrieved_info(state, _FakeRuntime({"meta_mysql_repository": meta_repo}))


def test_metric_dedup_by_name(monkeypatch):
    """A3：指标按 metric name 去重（两关键词同 name → 只剩 1）。

    实现按 `payload["id"]` 去重（`recall_metric.py:57-64`），
    而 `id == name` 是建库约定（`meta_knowledge_service.py:278,341`）：
    这里用 id == name 的 payload，使「按 id 去重」与「按 name 去重」等价。
    """
    _short_circuit_prompts(monkeypatch, [rm_mod])
    first = _metric("GMV", "GMV", desc="先到口径")
    second = _metric("GMV", "GMV", desc="后到口径")

    delta = _run_metric(
        _recall_state(["销售额"]),
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "metric_qdrant_repository": _FixedSearchRepo([first, second]),
        },
    )
    assert len(delta["retrieved_metrics"]) == 1, (
        f"同 name 指标应去重为 1 条，实际 {len(delta['retrieved_metrics'])}"
    )
    assert delta["retrieved_metrics"][0]["description"] == "先到口径", "指标去重应保留先到者"

    # 跨 keyword 同 name 去重
    delta2 = _run_metric(
        _recall_state(["销售额", "GMV"]),
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "metric_qdrant_repository": _PerCallSearchRepo(
                lambda i: [first] if i % 2 == 0 else [second]
            ),
        },
    )
    assert len(delta2["retrieved_metrics"]) == 1, "跨 keyword 同 name 指标应去重为 1 条"


def test_value_dedup_by_column_and_value(monkeypatch):
    """A4：取值按 (column_id, value) 去重。

    实现按 `payload["id"]` 去重（`recall_value.py:57-64`），
    而 id = f"{column_id}.{value}" 是建库约定（`meta_knowledge_service.py:253`）。
    """
    _short_circuit_prompts(monkeypatch, [rv_mod])
    v_hd = _value("dw.dim_org.org_name.华东", "dw.dim_org.org_name", "org_name", "华东")
    v_hd_again = dict(v_hd, table_name="dup")  # 同 id、不同其余字段：用来抓「后到覆盖」
    v_hn = _value("dw.dim_org.org_name.华南", "dw.dim_org.org_name", "org_name", "华南")

    delta = _run_value(
        _recall_state(["华东"]),
        {
            "llm": _FakeLlm(),
            "value_es_repository": _FixedSearchRepo([v_hd, v_hd_again, v_hn]),
        },
    )
    ids = [v["id"] for v in delta["retrieved_values"]]
    assert set(ids) == {"dw.dim_org.org_name.华东", "dw.dim_org.org_name.华南"}, (
        f"同 id 两次应去重成 1 条、同列不同 value 保留 2 条，实际 {ids}"
    )
    assert len(ids) == 2, f"同一 (column_id, value) 只能出现 1 次，实际 {ids}"
    assert len(ids) == len(set(ids)), "去重后 id 不得重复"
    hd = next(v for v in delta["retrieved_values"] if v["value"] == "华东")
    assert hd["table_name"] == "dw", (
        f"重复 (column_id,value) 应保留先到者（table_name=dw），实际 {hd['table_name']!r}"
    )


def test_three_way_results_never_overwrite_each_other(monkeypatch):
    """A5：三路结果落在三个独立 state 字段，互不覆盖。

    断言：
      ① 三个节点各自返回的 dict 只含自己的字段；
      ② 三个 delta 各自非空、结构不串（列有 table_id，指标有 relevant_columns，取值有 value）；
      ③ `merge_retrieved_info` 只返回 table_infos / metric_infos，**不回写** retrieved_*。
    """
    _short_circuit_prompts(monkeypatch, [rc_mod, rm_mod, rv_mod])

    state = _recall_state(["华东"])
    col_delta = _run_column(
        state,
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "column_qdrant_repository": _FixedSearchRepo(
                [_column("dws_store_day.gmv", "gmv")]
            ),
        },
    )
    metric_delta = _run_metric(
        state,
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "metric_qdrant_repository": _FixedSearchRepo([_metric("GMV", "GMV")]),
        },
    )
    value_delta = _run_value(
        state,
        {
            "llm": _FakeLlm(),
            "value_es_repository": _FixedSearchRepo(
                [_value("dws_store_day.gmv.华东", "dws_store_day.gmv", "gmv", "华东")]
            ),
        },
    )

    assert set(col_delta) == {"retrieved_columns"}
    assert set(metric_delta) == {"retrieved_metrics"}
    assert set(value_delta) == {"retrieved_values"}

    assert col_delta["retrieved_columns"] and "table_id" in col_delta["retrieved_columns"][0]
    assert metric_delta["retrieved_metrics"] and "relevant_columns" in metric_delta["retrieved_metrics"][0]
    assert value_delta["retrieved_values"] and "value" in value_delta["retrieved_values"][0]

    # 三路合并进 state：三个字段各自还在
    merged_state = {**state, **col_delta, **metric_delta, **value_delta}
    assert merged_state["retrieved_columns"] == col_delta["retrieved_columns"]
    assert merged_state["retrieved_metrics"] == metric_delta["retrieved_metrics"]
    assert merged_state["retrieved_values"] == value_delta["retrieved_values"]

    # merge_retrieved_info 的返回值不回写 retrieved_*（不覆盖）
    class _Meta:
        async def get_column_info_by_id(self, cid):
            return None

        async def get_key_column_by_table_id(self, table_id):
            return []

        async def get_table_info_by_id(self, table_id):
            return type(
                "_TableRow",
                (),
                {"name": table_id, "role": "fact", "description": "dws_store_day 表"},
            )()

    merge_delta = asyncio.run(
        merge_retrieved_info_runner(
            {
                "retrieved_columns": merged_state["retrieved_columns"],
                "retrieved_metrics": merged_state["retrieved_metrics"],
                "retrieved_values": merged_state["retrieved_values"],
                "identity": _IDENTITY_HQ,
            },
            _Meta(),
        )
    )
    assert set(merge_delta) == {"table_infos", "metric_infos"}, (
        f"merge 不应返回 retrieved_*（否则会覆盖三路结果），实际键 {set(merge_delta)}"
    )
    still = {**merged_state, **merge_delta}
    assert still["retrieved_columns"] == col_delta["retrieved_columns"]
    assert still["retrieved_metrics"] == metric_delta["retrieved_metrics"]
    assert still["retrieved_values"] == value_delta["retrieved_values"]


# ===========================================================================
# B. 三路缺一不可 [L0]：降级不静默
# ===========================================================================


def test_recall_column_failure_is_not_silent(monkeypatch):
    """B1：字段路挂了 → 不抛、返空、stage 可见、且有 warning 日志（两处分开断言）。"""
    _short_circuit_prompts(monkeypatch, [rc_mod])
    runtime = _FakeRuntime(
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "column_qdrant_repository": _ExplodingSearchRepo("字段库不可用"),
        }
    )
    with _capture_warnings() as records:
        delta = _run_column(_recall_state(["华东"]), None, runtime)

    assert delta == {"retrieved_columns": []}, f"单路失败应返回空列表，实际 {delta}"
    stages = [e.get("stage") for e in runtime.stream_writer.events if isinstance(e, dict)]
    assert "字段召回失败，已跳过" in stages, f"stage 中必须出现失败提示，实际 {stages}"

    warnings = [(lvl, msg) for lvl, msg in records if "字段 召回失败，已跳过" in msg]
    assert warnings, f"必须记 warning 日志（对应 stage「字段召回失败，已跳过」），实际捕获 {records}"
    assert warnings[0][0] == "WARNING", f"该日志应为 WARNING 级别，实际 {warnings[0][0]}"


def test_recall_metric_failure_is_not_silent(monkeypatch):
    """B2：指标路挂了 → 不抛、返空、stage 可见、且有 warning 日志。"""
    _short_circuit_prompts(monkeypatch, [rm_mod])
    runtime = _FakeRuntime(
        {
            "llm": _FakeLlm(),
            "embedding_client": _FakeEmbedding(),
            "metric_qdrant_repository": _ExplodingSearchRepo("指标库不可用"),
        }
    )
    with _capture_warnings() as records:
        delta = _run_metric(_recall_state(["销售额"]), None, runtime)

    assert delta == {"retrieved_metrics": []}, f"单路失败应返回空列表，实际 {delta}"
    stages = [e.get("stage") for e in runtime.stream_writer.events if isinstance(e, dict)]
    assert "指标召回失败，已跳过" in stages, f"stage 中必须出现失败提示，实际 {stages}"
    warnings = [(lvl, msg) for lvl, msg in records if "指标 召回失败，已跳过" in msg]
    assert warnings, f"必须记 warning 日志，实际捕获 {records}"
    assert warnings[0][0] == "WARNING"


def test_recall_value_failure_is_not_silent(monkeypatch):
    """B3：取值路（ES）挂了 → 不抛、返空、stage 可见、且有 warning 日志。"""
    _short_circuit_prompts(monkeypatch, [rv_mod])
    runtime = _FakeRuntime(
        {
            "llm": _FakeLlm(),
            "value_es_repository": _ExplodingSearchRepo("ES 不可用"),
        }
    )
    with _capture_warnings() as records:
        delta = _run_value(_recall_state(["华东"]), None, runtime)

    assert delta == {"retrieved_values": []}, f"单路失败应返回空列表，实际 {delta}"
    stages = [e.get("stage") for e in runtime.stream_writer.events if isinstance(e, dict)]
    assert "取值召回失败，已跳过" in stages, f"stage 中必须出现失败提示，实际 {stages}"
    warnings = [(lvl, msg) for lvl, msg in records if "取值 召回失败，已跳过" in msg]
    assert warnings, f"必须记 warning 日志，实际捕获 {records}"
    assert warnings[0][0] == "WARNING"


@pytest.mark.parametrize("failing", ["column", "metric", "value"])
def test_single_route_failure_leaves_other_two_intact(monkeypatch, failing):
    """B4：一路挂了，另两路照常返回（Scenario「单路失败不静默」的核心）。

    逐路对照：
      · 列路挂 → retrieved_columns == []，metric / value 各 1 条
      · 指标路挂 → retrieved_metrics == []，column / value 各 1 条
      · 取值路挂（ES 不可用）→ retrieved_values == []，column / metric 各 1 条
    """
    _short_circuit_prompts(monkeypatch, [rc_mod, rm_mod, rv_mod])

    col_repo = _ExplodingSearchRepo() if failing == "column" else _FixedSearchRepo(
        [_column("dws_store_day.gmv", "gmv")]
    )
    metric_repo = _ExplodingSearchRepo() if failing == "metric" else _FixedSearchRepo(
        [_metric("GMV", "GMV")]
    )
    value_repo = _ExplodingSearchRepo() if failing == "value" else _FixedSearchRepo(
        [_value("dw.dim_org.org_name.华东", "dw.dim_org.org_name", "org_name", "华东")]
    )

    state = _recall_state(["华东"])
    with _capture_warnings() as records:
        col_delta = _run_column(
            state,
            {"llm": _FakeLlm(), "embedding_client": _FakeEmbedding(),
             "column_qdrant_repository": col_repo},
        )
        metric_delta = _run_metric(
            state,
            {"llm": _FakeLlm(), "embedding_client": _FakeEmbedding(),
             "metric_qdrant_repository": metric_repo},
        )
        value_delta = _run_value(
            state,
            {"llm": _FakeLlm(), "value_es_repository": value_repo},
        )

    expect = {
        "column": ("retrieved_columns", col_delta),
        "metric": ("retrieved_metrics", metric_delta),
        "value": ("retrieved_values", value_delta),
    }
    for route, (key, delta) in expect.items():
        if route == failing:
            assert delta[key] == [], f"{route} 路失败应返回空列表，实际 {delta[key]}"
        else:
            assert len(delta[key]) == 1, (
                f"{route} 路应照常返回 1 条（failing={failing}），实际 {delta[key]}"
            )

    # 失败的只该有一路：warning 只出现一次
    assert len(records) == 1, f"应只有失败那一路记 warning，实际 {records}"


def test_graph_reaches_end_when_es_unavailable(monkeypatch):
    """B5：图级——ES 挂了，整轮仍跑完。

    断言 stage 序列：
      · 另两路 stage 仍在（获取相关列信息 / 召回指标数据）
      · 失败的那一路 stage「取值召回失败，已跳过」可见
      · 末 stage 仍是「执行SQL并返回结果」——整轮不失败
    """
    _short_circuit_prompts(monkeypatch, [])  # noop，图用 ScriptedLLM
    from app.agent.graph import graph

    llm = _ScriptedLLM(
        script={
            "字段语义扩展": '["订单金额", "销售额"]',
            "指标语义扩展": '["GMV"]',
            "取值语义扩展": '["华东"]',
            "候选表结构": "{}",
            "候选指标": "[]",
            "生成一条正确的": "好的，SQL如下：SELECT SUM(gmv) AS t FROM fact_order",
        }
    )

    async def _run():
        chunks = []
        async for chunk in graph.astream(
            input=_graph_state("查询华东区销售额"),
            context=_graph_context(llm),
            config={"configurable": {"thread_id": "retrieval-contract-es-down"}},
            stream_mode="custom",
        ):
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(_run())
    stages = [c.get("stage") for c in chunks if "stage" in c]

    assert "获取相关列信息" in stages, f"字段路应照常：{stages}"
    assert "召回指标数据" in stages, f"指标路应照常：{stages}"
    assert "取值召回失败，已跳过" in stages, f"取值路失败必须 stage 可见：{stages}"
    assert stages[-1] == "执行SQL并返回结果", f"整轮不应失败，末 stage 异常：{stages[-1]}"


# ---- 图级测试的最小假件（照 tests/test_graph_traversal.py 的形状，自包含） ----


class _ScriptedLLM(BaseChatModel):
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


class _MockEmbedding:
    async def aembed_query(self, text: str) -> list[float]:
        return [0.0] * 16


class _MockQdrant:
    async def search(self, embedding, score_threshold=0.6, limit=5):
        return []


class _MockMeta:
    async def get_column_info_by_id(self, column_id):
        return None

    async def get_key_column_by_table_id(self, table_id):
        return []

    async def get_table_info_by_id(self, table_id):
        return None

    async def get_metric_visible_roles(self, names):
        return {}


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


class _MockDW:
    async def get_db_info(self):
        return {"version": "8.0.36", "dialect": "mysql"}

    async def fetch_store_ids(self, org_paths):
        return ["S00001"]

    async def validate_sql(self, sql):
        return None

    async def execute_sql(self, sql):
        if "dim_org" in sql:
            return _ORG_ROWS
        return [{"ok": 1}]


def _graph_context(llm):
    from app.agent.context import DataAgentContext

    return DataAgentContext(
        llm=llm,
        embedding_client=_MockEmbedding(),
        column_qdrant_repository=_MockQdrant(),
        metric_qdrant_repository=_MockQdrant(),
        value_es_repository=_ExplodingSearchRepo("模拟 ES 停机"),
        meta_mysql_repository=_MockMeta(),
        dw_mysql_repository=_MockDW(),
    )


def _graph_state(query: str):
    from app.agent.state import DataAgentState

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
        identity=dict(_IDENTITY_HQ),
        access_plan=None,
        analysis_intent=None,
    )


# ===========================================================================
# C. 三路召回参数（当前值）[L1]
# ===========================================================================

_SPEC_ROW_RE = re.compile(
    r"^\|\s*(字段向量|指标向量|维度取值)\s*\|"
    r"[^|]*\|[^|]*\|\s*([\d.]+)\s*/\s*([\d.]+)\s*\|"
    r"[^|]*\|\s*$",
)

# spec 表格行标签 → (仓储类, 阈值参数名, limit 参数名, 定义位置里应出现的函数名)
_SPEC_ROUTE_TO_SEARCH = {
    "字段向量": (ColumnQdrantRepository, "score_threshold", "limit", "column_qdrant_repository.search"),
    "指标向量": (MetricQdrantRepository, "score_threshold", "limit", "metric_qdrant_repository.search"),
    "维度取值": (ValueEsRepository, "threshold", "limit", "value_es_repository.search"),
}


def _parse_spec_params():
    """从 spec.md 解析表格：返回 {路由: (阈值, limit, 定义位置)}；不硬编码数值。"""
    text = SPEC_FILE.read_text(encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        m = _SPEC_ROW_RE.match(line.strip())
        if m:
            rows[m.group(1)] = (float(m.group(2)), int(float(m.group(3))), line)
    return rows


def test_search_defaults_match_spec_table():
    """C1：三处 search 的默认参数 == spec.md 表格值（**从 spec 解析**，不硬编码）。

    断言：
      · spec 表格正好解析出 3 行（字段向量 / 指标向量 / 维度取值）
      · 每行阈值、limit 与其「定义位置」所指的仓储类 `search` 签名默认值相等
      · 「定义位置」文本确实指向对应的 `xxx_repository.search`
    """
    parsed = _parse_spec_params()
    assert set(parsed) == set(_SPEC_ROUTE_TO_SEARCH), (
        f"spec 表格应解析出三路，实际 {sorted(parsed)}"
    )

    for route, (repo_cls, thresh_param, limit_param, expect_def) in _SPEC_ROUTE_TO_SEARCH.items():
        threshold, limit, raw = parsed[route]
        assert expect_def in raw, f"spec 表格「定义位置」应指向 {expect_def}，实际行：{raw}"

        params = inspect.signature(repo_cls.search).parameters
        assert params[thresh_param].default == threshold, (
            f"{route}：spec 阈值 {threshold} 与 "
            f"{repo_cls.__name__}.search({thresh_param} 默认值 "
            f"{params[thresh_param].default}) 不一致"
        )
        assert params[limit_param].default == limit, (
            f"{route}：spec limit {limit} 与 "
            f"{repo_cls.__name__}.search(limit 默认值 "
            f"{params[limit_param].default}) 不一致"
        )


def test_recall_nodes_do_not_override_search_defaults():
    """C2：三个 recall 节点调 search() **不传参**（吃默认值，而不是在调用点另写数字）。

    AST 断言：每个节点文件里恰好 1 处 `.search(...)` 调用，且只有 1 个位置参数
    （embedding / keyword），没有任何关键字参数（如 limit=10）。
    反证：给某个调用加 `limit=10` → 本测试红。
    """
    node_files = {
        "recall_column": ROOT / "app" / "agent" / "nodes" / "recall_column.py",
        "recall_metric": ROOT / "app" / "agent" / "nodes" / "recall_metric.py",
        "recall_value": ROOT / "app" / "agent" / "nodes" / "recall_value.py",
    }
    for name, path in node_files.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        calls = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "search"
        ]
        assert len(calls) == 1, f"{name} 应恰好有 1 处 search 调用，实际 {len(calls)}"
        call = calls[0]
        assert len(call.args) == 1, (
            f"{name} 的 search 调用应只传 1 个位置参数（embedding/keyword），"
            f"实际 {len(call.args)} 个"
        )
        assert not call.keywords, (
            f"{name} 的 search 调用不得覆盖默认参数（如 limit=），"
            f"实际关键字参数：{[k.arg for k in call.keywords]}"
        )


def test_multi_keyword_union_has_no_upper_bound_except_keywords_times_limit(monkeypatch):
    """C3：多关键词并集——每个关键词各查一次、结果取并集，上限 = 关键词数 × limit。

    spec.md:21-22：「每个扩展关键词各执行一次检索，结果为多关键词结果的并集，
    再按 id 去重。故实际条数不可预知，上限为『关键词数 × limit』。」

    构造：2 个关键词，每次 search 返回 limit（取自签名默认值）条互不重复的新列
    → 并集条数 == 2 × limit，且无重复。
    """
    _short_circuit_prompts(monkeypatch, [rc_mod])
    limit = inspect.signature(ColumnQdrantRepository.search).parameters["limit"].default
    keywords = ["华东", "华南"]
    repo = _PerCallSearchRepo(
        lambda i: [
            _column(f"t.c{i}_{j}", f"c{i}_{j}", table_id="t")
            for j in range(limit)
        ]
    )
    delta = _run_column(
        _recall_state(keywords),
        {"llm": _FakeLlm(), "embedding_client": _FakeEmbedding(),
         "column_qdrant_repository": repo},
    )
    ids = [c["id"] for c in delta["retrieved_columns"]]

    assert repo.calls == len(keywords), (
        f"每个关键词各检索一次：期望 {len(keywords)} 次，实际 {repo.calls} 次"
    )
    assert len(ids) == len(set(ids)), f"并集必须按 id 去重，实际出现重复：{ids}"
    assert len(ids) == len(keywords) * limit, (
        f"并集条数应为 关键词数 × limit = {len(keywords) * limit}，实际 {len(ids)}"
    )
    assert len(ids) <= len(keywords) * limit, "并集条数不得超过 关键词数 × limit"
