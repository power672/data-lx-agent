"""表保护（metric-aware-table-protection）

覆盖四件事：

1. **保护来源**：`relevant_columns` 里的 `表.列` → 表名，取**倒数第二段**
   （口径里有 `dw.dim_store` 这种三段写法，取第一段会得到 `dw`）。
2. **整表恢复**：受保护的表被 LLM 整个剪掉 → 用召回原貌加回。
3. **补列**：表还在但点名的列被剪 → 只补这些列，不带回噪音列。
4. **不干预**：没有命中指标时，表清单与 LLM 输出完全一致（不改变既有行为）。

为什么必须有第 4 条：`filter_table` 原本就服务全部 41 条用例，表保护若在
「无指标」时也动手，等于给所有用例加了一个未经验证的副作用。
"""

import asyncio
import ast
import inspect
import textwrap

from app.agent.nodes.filter_table import (
    apply_table_protection,
    filter_table,
    protected_tables_from_metrics,
)


# ── 桩 ────────────────────────────────────────────────────────────────────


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
    """短路 `prompt | llm | JsonOutputParser()`，直接返回固定表→列映射。"""

    def __init__(self, result):
        self._result = result
        self.seen_inputs = None

    async def ainvoke(self, inputs):
        self.seen_inputs = inputs
        return self._result


class _FakePrompt:
    def __or__(self, other):
        return other


class _FakeLlm:
    def __or__(self, other):
        return other


# ── 夹具 ──────────────────────────────────────────────────────────────────


def _col(name, role="measure"):
    return {
        "name": name,
        "type": "DECIMAL(18,2)",
        "role": role,
        "examples": [],
        "description": f"{name} 说明",
        "alias": [],
    }


def _table(name, columns):
    return {
        "name": name,
        "role": "fact",
        "description": f"{name} 说明",
        "columns": [_col(c) for c in columns],
    }


def _sales_per_sqm():
    """真实 relevant_columns（conf/meta_config_chain.yaml 原文）。"""
    return {
        "name": "sales_per_sqm",
        "description": "日均坪效",
        "relevant_columns": [
            "dws_store_day.gmv",
            "dws_store_day.date_id",
            "dim_store.area_sqm",
        ],
        "alias": ["坪效"],
        "formula": (
            "SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)"
            "/(SELECT SUM(dw.dim_store.area_sqm) FROM dw.dim_store WHERE dw.dim_store.store_id IN "
            "(SELECT DISTINCT store_id FROM dw.dws_store_day WHERE date_id BETWEEN 本期起 AND 本期止))"
        ),
    }


def _tables():
    return [
        _table("ads_store_month", ["store_id", "month_key", "gmv", "orders", "customers"]),
        _table("dws_store_day", ["store_id", "date_id", "gmv", "orders", "customers", "qty"]),
        _table("dim_store", ["store_id", "org_id", "area_sqm", "city"]),
    ]


def _run_filter_table(monkeypatch, llm_result, metric_infos):
    """跑一次 filter_table，返回最终表清单（与 state 里的那份）。"""
    import app.agent.nodes.filter_table as mod

    fake_chain = _FakeChain(llm_result)
    monkeypatch.setattr(mod, "PromptTemplate", lambda **kwargs: _FakePrompt())
    monkeypatch.setattr(mod, "JsonOutputParser", lambda: fake_chain)

    table_infos = _tables()
    state = {
        "query": "2026 年 11 月的坪效是多少",
        "table_infos": table_infos,
        "metric_infos": metric_infos,
    }
    asyncio.run(filter_table(state, _FakeRuntime({"llm": _FakeLlm()})))
    return table_infos, fake_chain


# ── 一、保护来源 ──────────────────────────────────────────────────────────


def test_protected_tables_from_relevant_columns():
    """`dws_store_day.gmv` → 表 `dws_store_day`，列 `gmv`。"""
    protected = protected_tables_from_metrics([_sales_per_sqm()])
    assert set(protected) == {"dws_store_day", "dim_store"}
    assert protected["dws_store_day"] == {"gmv", "date_id"}
    assert protected["dim_store"] == {"area_sqm"}


def test_schema_qualified_reference_takes_second_to_last_segment():
    """`dw.dim_store.area_sqm` → 表是 `dim_store`，不是 `dw`。

    口径原文就有 `FROM dw.dim_store` 这种三段写法；若取第一段，
    保护会去保一个叫 `dw` 的「表」，而它根本不在候选里。
    """
    protected = protected_tables_from_metrics([
        {"name": "x", "relevant_columns": ["dw.dim_store.area_sqm"]}
    ])
    assert set(protected) == {"dim_store"}
    assert "dw" not in protected


def test_table_only_reference_protects_whole_table():
    """只写表名不写列名时，整表受保护（列集合为空）。"""
    protected = protected_tables_from_metrics([
        {"name": "x", "relevant_columns": ["fact_order"]}
    ])
    assert set(protected) == {"fact_order"}
    assert protected["fact_order"] == set()


def test_no_metrics_yields_no_protection():
    assert protected_tables_from_metrics([]) == {}
    assert protected_tables_from_metrics([{"name": "x", "relevant_columns": []}]) == {}


# ── 二、整表恢复（确定性桩验证：用户点名的那条）────────────────────────────


def test_stub_returns_only_ads_store_month_still_keeps_dws_store_day(monkeypatch):
    """**用户点名的验收一**：桩只返回 `['ads_store_month']`，
    最终表清单仍必须含 `dws_store_day`。

    这是整个变更的核心断言：保护不依赖模型是否遵守提示词。
    """
    table_infos, _ = _run_filter_table(
        monkeypatch,
        llm_result={"ads_store_month": ["store_id", "month_key", "gmv"]},
        metric_infos=[_sales_per_sqm()],
    )
    names = [t["name"] for t in table_infos]
    assert "dws_store_day" in names, f"表保护失效，实际表清单={names}"
    assert "ads_store_month" in names


def test_restored_table_carries_its_full_columns(monkeypatch):
    """整表恢复时用召回原貌：列不能丢。

    只把表名加回、列留空，等于换个方式让口径算不出来。
    """
    table_infos, _ = _run_filter_table(
        monkeypatch,
        llm_result={"ads_store_month": ["store_id", "month_key", "gmv"]},
        metric_infos=[_sales_per_sqm()],
    )
    dws = next(t for t in table_infos if t["name"] == "dws_store_day")
    column_names = [c["name"] for c in dws["columns"]]
    assert "date_id" in column_names, "恢复的表必须带 date_id，否则天数分母仍无列可算"
    assert "gmv" in column_names


# ── 三、补列 ──────────────────────────────────────────────────────────────


def test_kept_table_gets_back_protected_columns_only(monkeypatch):
    """表被留下但点名的列被剪 → 只补点名的列，不把噪音列（qty）带回来。"""
    table_infos, _ = _run_filter_table(
        monkeypatch,
        llm_result={
            "ads_store_month": ["store_id", "month_key", "gmv"],
            # dws_store_day 被留下，但 date_id 被剪掉了
            "dws_store_day": ["store_id", "gmv"],
        },
        metric_infos=[_sales_per_sqm()],
    )
    dws = next(t for t in table_infos if t["name"] == "dws_store_day")
    column_names = [c["name"] for c in dws["columns"]]
    assert "date_id" in column_names
    assert "qty" not in column_names, "噪音列不该被顺手带回来"


def test_merged_table_is_not_duplicated(monkeypatch):
    """表已在清单里时不得再加一份（会出现重名表，YAML 里两个同名键）。"""
    table_infos, _ = _run_filter_table(
        monkeypatch,
        llm_result={"ads_store_month": ["store_id"], "dws_store_day": ["date_id"]},
        metric_infos=[_sales_per_sqm()],
    )
    names = [t["name"] for t in table_infos]
    assert len(names) == len(set(names)), f"出现重复表：{names}"


# ── 四、不干预 ────────────────────────────────────────────────────────────


def test_no_metric_keeps_llm_output_untouched(monkeypatch):
    """没有命中指标时，表清单 == LLM 输出（既有行为一字不改）。"""
    table_infos, _ = _run_filter_table(
        monkeypatch,
        llm_result={"ads_store_month": ["store_id", "month_key", "gmv"]},
        metric_infos=[],
    )
    assert [t["name"] for t in table_infos] == ["ads_store_month"]
    assert [c["name"] for c in table_infos[0]["columns"]] == ["store_id", "month_key", "gmv"]


def test_metric_columns_reach_the_prompt(monkeypatch):
    """口径依赖必须真的进了 prompt 入参（否则「让模型知道」只是文档承诺）。"""
    _, chain = _run_filter_table(
        monkeypatch,
        llm_result={"ads_store_month": ["store_id"]},
        metric_infos=[_sales_per_sqm()],
    )
    rendered = chain.seen_inputs["metric_columns"]
    assert "sales_per_sqm" in rendered
    assert "dws_store_day.date_id" in rendered
    assert "必须保留" in rendered


def test_table_not_recalled_is_reported_not_invented():
    """召回到不了的表只能记日志，不能凭空造一张空表。"""
    protected = protected_tables_from_metrics([_sales_per_sqm()])
    table_infos = [_table("ads_store_month", ["store_id"])]
    restored, patched, missing = apply_table_protection(
        table_infos, {"ads_store_month": _table("ads_store_month", ["store_id"])}, protected
    )
    assert set(missing) == {"dws_store_day", "dim_store"}
    assert restored == []
    assert [t["name"] for t in table_infos] == ["ads_store_month"]


# ── 五、集成点在路径上（守卫 + 反证）──────────────────────────────────────
#
# 为什么需要这两条：上面 11 条全在测 `apply_table_protection` **函数本身**，
# 它们全部通过也证明不了「filter_table 会调它」。若有人删掉 filter_table 里
# 那一行调用，11 条一条都不会红——函数还在，只是没人用。
#
# ⚠️ 刻意不用 `mock.assert_called`：mock 只看「被调用过」这个事实。
# 若调用写在分支里（例如 `if protected:`），而当前用例走的分支不满足条件，
# mock 依然会通过——它证明的是「这行代码存在」，不是「这条路径会走到」。
# 所以用**计数器 + 明确的分支输入**：给定「表被剪掉」这个输入，调用次数必须
# 恰好是 1 次。多一次是重复保护，零次是漏调，都能抓住。


def _count_protection_calls(monkeypatch, module, *, strip_call_in_source=False):
    """包一层计数器替换 `apply_table_protection`，返回计数器（单元素 list）。

    `strip_call_in_source=True` 时**真的从源码里删掉那行调用**再编译，
    用来模拟「有人改代码时漏了这行」。这比 monkeypatch 成 no-op 更接近漏调：
    no-op 仍然会执行一次（计数器仍是 1），根本抓不住。

    编译后的函数用 `module.__dict__` 作 globals——必须是**同一个** dict，
    否则 `monkeypatch.setattr(module, ...)` 打不到它，桩 LLM 也传不进去。
    """
    calls = [0]
    original = module.apply_table_protection

    def counting_wrapper(*args, **kwargs):
        calls[0] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "apply_table_protection", counting_wrapper)

    if not strip_call_in_source:
        return calls, module.filter_table

    # 从源码里抹掉调用：把 `restored, patched, missing = apply_table_protection(...)`
    # 整段替换成空赋值，并保留后面的日志分支（那里会引用这三个名字）。
    source = inspect.getsource(module.filter_table)
    node = ast.parse(textwrap.dedent(source)).body[0]
    call_stmt = None
    for stmt in node.body:
        if (
            isinstance(stmt, ast.Assign)
            and isinstance(stmt.value, ast.Call)
            and isinstance(stmt.value.func, ast.Name)
            and stmt.value.func.id == "apply_table_protection"
        ):
            call_stmt = stmt
            break
    assert call_stmt is not None, "源码里找不到 apply_table_protection 的调用，守卫已失效"

    # 用等价的空赋值替换（保持后续 `restored/patched/missing` 可用）
    node.body[node.body.index(call_stmt)] = ast.parse(
        "restored, patched, missing = [], [], []"
    ).body[0]

    patched_source = ast.unparse(ast.fix_missing_locations(node))
    # globals 传 module.__dict__ 本身：与 monkeypatch 的目标是同一个 dict
    exec(compile(patched_source, "<filter_table_without_protection>", "exec"), module.__dict__)
    return calls, module.filter_table


def _run_node(monkeypatch, node_func, module, llm_result, metric_infos):
    """用桩 LLM 跑一次给定节点函数，返回最终表清单。"""
    fake_chain = _FakeChain(llm_result)
    monkeypatch.setattr(module, "PromptTemplate", lambda **kwargs: _FakePrompt())
    monkeypatch.setattr(module, "JsonOutputParser", lambda: fake_chain)

    table_infos = _tables()
    state = {
        "query": "2026 年 11 月的坪效是多少",
        "table_infos": table_infos,
        "metric_infos": metric_infos,
    }
    asyncio.run(node_func(state, _FakeRuntime({"llm": _FakeLlm()})))
    return table_infos


def test_protection_is_invoked_in_filter_table_path(monkeypatch):
    """① `filter_table` 的路径上，保护恰好被调用一次。

    输入刻意选「表会被剪掉」那个分支：桩 LLM 只返回 `ads_store_month`，
    而 `sales_per_sqm` 点名了 `dws_store_day` —— 这正是生产中触发保护的情形。
    计数 == 1 同时排除了两种退化：漏调（0）与重复保护（2）。
    """
    import app.agent.nodes.filter_table as mod

    calls, node_func = _count_protection_calls(monkeypatch, mod)
    table_infos = _run_node(
        monkeypatch, node_func, mod,
        llm_result={"ads_store_month": ["store_id", "month_key", "gmv"]},
        metric_infos=[_sales_per_sqm()],
    )

    assert calls[0] == 1, f"保护应被调用 1 次，实际 {calls[0]} 次（0=漏调，>1=重复）"
    # 顺带确认这次调用真的生效了（计数 1 但没起作用同样没意义）
    assert "dws_store_day" in [t["name"] for t in table_infos]


def test_protection_guard_catches_missing_invocation(monkeypatch):
    """② 反证：**从源码里删掉那行调用**后，① 必须红。

    这一步的意义：证明 ① 是「能抓住漏调」的守卫，不是永远绿的断言。
    若把保护调用删掉，① 的计数会是 0；这里直接断言这个 0，等于断言
    「① 在漏调时一定会失败」。

    ⚠️ 不能只是 monkeypatch 成 no-op：no-op 仍然会被执行一次，计数器仍是 1，
    根本抓不住漏调。必须真的从源码里删掉那行。
    """
    import app.agent.nodes.filter_table as mod

    calls, node_func = _count_protection_calls(
        monkeypatch, mod, strip_call_in_source=True
    )
    table_infos = _run_node(
        monkeypatch, node_func, mod,
        llm_result={"ads_store_month": ["store_id", "month_key", "gmv"]},
        metric_infos=[_sales_per_sqm()],
    )

    # 漏调时计数为 0 —— 即 ① 里的 `assert calls[0] == 1` 会失败
    assert calls[0] == 0, "删掉调用后计数仍非 0，说明 ① 抓不住漏调"
    # 而且保护确实没生效（表真的丢了）——这是「① 会红」的物质基础
    assert "dws_store_day" not in [t["name"] for t in table_infos]
