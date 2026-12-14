"""召回层权限过滤单测（M1b-2，B1/B2/B3）

真实泄漏点是「不可见列进入 prompt」：列一旦进了 generate_sql 的上下文，
模型就可能直接生成含该列的 SQL，事后再裁只是补救。
本文件覆盖三处过滤点：recall_column / recall_value / merge_retrieved_info 末道。
"""

import asyncio

from app.agent.nodes.merge_retrieved_info import merge_retrieved_info
from app.agent.nodes.recall_column import recall_column
from app.agent.nodes.recall_value import recall_value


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
    """关键词扩展链的终点：固定返回空列表（不扩词，只用 state.keywords）。"""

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


def _column(cid, name, table_id=None):
    return {
        "id": cid,
        "name": name,
        "type": "decimal",
        "role": "dimension",
        "examples": [],
        "description": f"{name} 说明",
        "alias": [name],
        "table_id": table_id or cid.split(".")[0],
    }


class _FakeColumnRepo:
    def __init__(self, columns):
        self._columns = columns

    async def search(self, _embedding):
        return list(self._columns)


def _run_recall_column(monkeypatch, columns, allowed):
    import app.agent.nodes.recall_column as mod

    monkeypatch.setattr(mod, "PromptTemplate", lambda **kwargs: _FakePrompt())
    context = {
        "llm": _FakeLlm(),
        "embedding_client": _FakeEmbedding(),
        "column_qdrant_repository": _FakeColumnRepo(columns),
    }
    state = {
        "query": "2026 年 11 月的成本和销售额",
        "keywords": ["成本"],
        "identity": {"user_id": "u-fr-01", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": allowed},
    }
    return asyncio.run(recall_column(state, _FakeRuntime(context)))


def test_recall_column_drops_sensitive(monkeypatch):
    """召回结果含 cost 列 → 被过滤，public 列保留。"""
    columns = [
        _column("dws_store_day.cost", "cost"),
        _column("dws_store_day.gmv", "gmv"),
        _column("dim_product.cost_price", "cost_price"),
    ]
    result = _run_recall_column(monkeypatch, columns, ["public"])

    kept_ids = [c["id"] for c in result["retrieved_columns"]]
    assert kept_ids == ["dws_store_day.gmv"]
    assert all(c["name"] != "cost" for c in result["retrieved_columns"])


def test_recall_column_keeps_sensitive_when_allowed(monkeypatch):
    """allowed 含 cost → 成本列保留。"""
    columns = [
        _column("dws_store_day.cost", "cost"),
        _column("dws_store_day.gmv", "gmv"),
    ]
    result = _run_recall_column(monkeypatch, columns, ["public", "cost"])

    kept_ids = {c["id"] for c in result["retrieved_columns"]}
    assert kept_ids == {"dws_store_day.cost", "dws_store_day.gmv"}


# ============ B2：recall_value（节点内合并后过滤） ============

def _value(vid, column_id, column_name, table_id=None, value="v"):
    return {
        "id": vid,
        "value": value,
        "type": "string",
        "column_id": column_id,
        "column_name": column_name,
        "table_id": table_id or column_id.split(".")[0],
        "table_name": table_id or column_id.split(".")[0],
    }


class _FakeValueRepo:
    def __init__(self, values):
        self._values = values

    async def search(self, _keyword):
        return list(self._values)


def _run_recall_value(monkeypatch, values, allowed):
    import app.agent.nodes.recall_value as mod

    monkeypatch.setattr(mod, "PromptTemplate", lambda **kwargs: _FakePrompt())
    context = {"llm": _FakeLlm(), "value_es_repository": _FakeValueRepo(values)}
    state = {
        "query": "成本是多少",
        "keywords": ["成本"],
        "identity": {"user_id": "u-fr-01", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": allowed},
    }
    return asyncio.run(recall_value(state, _FakeRuntime(context)))


def test_recall_value_filters_sensitive_column(monkeypatch):
    """取值所属列为 cost → 被过滤；public 列的取值保留。"""
    values = [
        _value("v1", "dws_store_day.cost", "cost"),
        _value("v2", "dws_store_day.gmv", "gmv"),
        _value("v3", "dim_product.cost_price", "cost_price"),
    ]
    result = _run_recall_value(monkeypatch, values, ["public"])

    kept_ids = [v["id"] for v in result["retrieved_values"]]
    assert kept_ids == ["v2"]


def test_recall_value_keeps_when_allowed(monkeypatch):
    """allowed 含 cost → 取值全保留。"""
    values = [
        _value("v1", "dws_store_day.cost", "cost"),
        _value("v2", "dws_store_day.gmv", "gmv"),
    ]
    result = _run_recall_value(monkeypatch, values, ["public", "cost"])

    assert {v["id"] for v in result["retrieved_values"]} == {"v1", "v2"}


# ============ B3：merge_retrieved_info 末道过滤 ============

class _ColumnRow:
    """假 meta 行对象：模拟 ColumnInfoMySQL 的属性访问（不是 dict）。"""

    def __init__(self, cid, name, table_id=None):
        self.id = cid
        self.name = name
        self.type = "decimal"
        self.role = "dimension"
        self.examples = []
        self.description = f"{name} 说明"
        self.alias = [name]
        self.table_id = table_id or cid.split(".")[0]


class _TableRow:
    def __init__(self, table_id):
        self.name = table_id
        self.role = "fact"
        self.description = f"{table_id} 表"


class _FakeMetaRepoForMerge:
    """假 meta 仓储：模拟「补列」两条绕过召回的路径。"""

    def __init__(self):
        self._columns = {
            # ① 指标 relevant_columns 补入（含一个敏感列）
            "dws_store_day.cost": _ColumnRow("dws_store_day.cost", "cost"),
            "dws_store_day.gmv": _ColumnRow("dws_store_day.gmv", "gmv"),
        }

    async def get_column_info_by_id(self, cid):
        return self._columns.get(cid)

    async def get_key_column_by_table_id(self, table_id):
        # ② 主外键补入：这里故意返回一个敏感列，模拟 key 列是敏感列的情形
        if table_id == "dws_store_day":
            return [_ColumnRow("dws_store_day.cost", "cost")]
        return []

    async def get_table_info_by_id(self, table_id):
        return _TableRow(table_id)


def test_merge_retrieved_info_drops_sensitive_from_backfill():
    """merge 的补列路径（指标 relevant_columns / 主外键）带出的敏感列必须被剔除。"""
    meta_repo = _FakeMetaRepoForMerge()
    context = {"meta_mysql_repository": meta_repo}
    state = {
        "retrieved_columns": [_column("dws_store_day.gmv", "gmv")],
        "retrieved_values": [],
        "retrieved_metrics": [
            {
                "id": "GMV",
                "name": "GMV",
                "description": "销售额",
                "relevant_columns": ["dws_store_day.gmv", "dws_store_day.cost"],
                "alias": ["销售额"],
            }
        ],
        "identity": {"user_id": "u-fr-01", "role": "franchisee",
                     "org_paths": ["/HQ/R02/"], "visible_cols": ["public"]},
    }
    result = asyncio.run(merge_retrieved_info(state, _FakeRuntime(context)))

    all_column_names = [
        c["name"] for t in result["table_infos"] for c in t["columns"]
    ]
    assert "cost" not in all_column_names
    assert "gmv" in all_column_names


def test_merge_retrieved_info_keeps_sensitive_when_allowed():
    """allowed 含 cost → 补列不被剔除。"""
    meta_repo = _FakeMetaRepoForMerge()
    context = {"meta_mysql_repository": meta_repo}
    state = {
        "retrieved_columns": [_column("dws_store_day.gmv", "gmv")],
        "retrieved_values": [],
        "retrieved_metrics": [
            {
                "id": "GMV",
                "name": "GMV",
                "description": "销售额",
                "relevant_columns": ["dws_store_day.gmv", "dws_store_day.cost"],
                "alias": ["销售额"],
            }
        ],
        "identity": {"user_id": "u-admin", "role": "hq",
                     "org_paths": ["/HQ/"], "visible_cols": ["public", "cost"]},
    }
    result = asyncio.run(merge_retrieved_info(state, _FakeRuntime(context)))

    all_column_names = [
        c["name"] for t in result["table_infos"] for c in t["columns"]
    ]
    assert "cost" in all_column_names
    assert "gmv" in all_column_names
