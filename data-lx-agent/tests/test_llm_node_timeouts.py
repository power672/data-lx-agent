"""关键路径 LLM 节点护栏（llm-node-timeouts）

覆盖四条：

1. **反证 1**：`filter_table` 的 LLM 调用永不返回 → 60 秒后必须降级
   （返回全部候选表）+ 推 stage 帧 + 记 `degraded`，**且节点仍然正常返回**
   （不抛异常、不返回空）。
2. **反证 2**：`get_llm()` 必须带 `request_timeout=90`，且必须**显式**
   `max_retries=0`（不传时 SDK 默认重试 2 次，90s × 3 ≈ 270s > 180s 预算）。
3. **不静默**：降级时 stage 帧与 `degraded` 标记必须同时产生，
   缺一项即「静默用全表」。
4. **降级与失败正交**：降级轮次在评测里计 DEGRADED，既不算 PASS 也不算 FAIL。
   注意这不只是「打个标记」——降级轮必须**退出判定分母**，见
   `test_degraded_round_is_excluded_from_verdict`。初版只打标记不改判定，
   导致 C38「降级 + 答案为空」仍被记成 PASS。

为什么反证 1 必须真的等 60 秒而不是把超时改成 0.01 秒：换个思路——把
`FILTER_TABLE_TIMEOUT_S` 打到 0.05 秒，仍然走的是**同一个** `asyncio.wait_for`
代码路径，只是等的时长变短。这样测的是「超时后走降级分支」这件事，
而不是「60 这个数字」；后者由第 2 条常量断言单独守。等 60 秒会让整个测试
套件慢 60 秒，收益是零。
"""

import asyncio
import ast
import pathlib

import pytest

from app.agent.nodes import filter_table as ft_mod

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


class _NeverReturnsChain:
    """LLM 调用永不返回——模拟端点卡住（2026-12-29 C18/C40 的真实形态）。"""

    def __init__(self):
        self.cancelled = False

    async def ainvoke(self, inputs):
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            # `wait_for` 超时后会 cancel 内部任务；这里必须让它传播，
            # 否则 wait_for 会一直等到 sleep 结束（那就测不到超时了）。
            self.cancelled = True
            raise


class _FakePrompt:
    def __or__(self, other):
        return other


class _FakeLlm:
    def __or__(self, other):
        return other


def _col(name, role="measure"):
    return {"name": name, "type": "DECIMAL(18,2)", "role": role,
            "examples": [], "description": f"{name} 说明", "alias": []}


def _table(name, columns):
    return {"name": name, "role": "fact", "description": f"{name} 说明",
            "columns": [_col(c) for c in columns]}


def _tables():
    return [
        _table("ads_store_month", ["store_id", "month_key", "gmv"]),
        _table("dws_store_day", ["store_id", "date_id", "gmv"]),
        _table("dim_store", ["store_id", "org_id", "area_sqm"]),
    ]


def _sales_per_sqm():
    """真实口径（conf/meta_config_chain.yaml）：点名了 dws_store_day 与 dim_store。"""
    return {
        "name": "sales_per_sqm",
        "description": "日均坪效",
        "relevant_columns": ["dws_store_day.gmv", "dws_store_day.date_id",
                             "dim_store.area_sqm"],
        "alias": ["坪效"],
    }


def _run_with_chain(monkeypatch, chain, metric_infos=None, timeout_s=0.05):
    """把 chain 接到 filter_table 上跑一次，返回 (state_delta, writer, chain)。"""
    monkeypatch.setattr(ft_mod, "PromptTemplate", lambda **kwargs: _FakePrompt())
    monkeypatch.setattr(ft_mod, "JsonOutputParser", lambda: chain)
    monkeypatch.setattr(ft_mod, "FILTER_TABLE_TIMEOUT_S", timeout_s)

    runtime = _FakeRuntime({"llm": _FakeLlm()})
    state = {
        "query": "2026 年 11 月的坪效是多少",
        "table_infos": _tables(),
        "metric_infos": metric_infos if metric_infos is not None else [],
    }
    delta = asyncio.run(ft_mod.filter_table(state, runtime))
    return delta, runtime.stream_writer, chain


# ── 一、反证 1：LLM 永不返回 → 60 秒后降级，节点仍正常返回 ─────────────────


def test_filter_table_degrades_when_llm_never_returns(monkeypatch):
    """**反证 1 的核心**：LLM 挂死 → 降级为不剪表，而不是让整轮失败。

    断言四件事，缺一不可：
      ① 表清单 = **全部**候选表（没剪）
      ② 推了 stage 帧，且文案说明「表筛选超时」
      ③ `degraded` 标记写进了 state 增量（→ 审计 → 评测）
      ④ 节点**正常返回**（没抛 TimeoutError，没返回 None）
    """
    chain = _NeverReturnsChain()
    delta, writer, _ = _run_with_chain(monkeypatch, chain)

    # ① 不剪表：三张候选表原样保留
    names = [t["name"] for t in delta["table_infos"]]
    assert names == ["ads_store_month", "dws_store_day", "dim_store"], \
        f"降级必须保留全部候选表，实际 {names}"
    assert len(names) == 3

    # ② stage 帧（用户侧可见，不是卡死）
    stages = [e.get("stage") for e in writer.events if isinstance(e, dict)]
    assert any("表筛选超时" in (s or "") for s in stages), \
        f"降级必须推 stage 帧，实际帧 {stages}"
    assert any("已保留全部候选表" in (s or "") for s in stages)

    # ③ degraded 标记
    assert delta["degraded"] == ft_mod.DEGRADED_FILTER_TABLE_TIMEOUT == "filter_table_timeout"

    # ④ 正常返回（能走到这里就说明没抛异常）
    assert "table_infos" in delta

    # 内部任务确实被取消了（没有泄漏一个睡 3600 秒的协程）
    assert chain.cancelled is True


def test_degrade_keeps_table_infos_untouched(monkeypatch):
    """降级路径的语义是「完全不碰表清单」——逐字段等于输入。

    这条测试是被实现纠正过的（2026-12-29）：初版我断言「降级后仍会补
    `area_sqm` 列」，跑出来红了。查下去发现是**测试的前提错了**，不是代码错：
    降级发生在 LLM 调用处，而剪裁发生在其后的第 2 步——降级时根本还没剪过任何
    列，所以「补列」规则（`need <= have` 就跳过）必然不触发。初版实现里那段
    调用是死代码，会让人误以为「降级路径也做了保护」。

    所以正确的断言不是「补了列」，而是「一个字段都没动」：降级的定义就是
    原样放行。表保护只在正常路径上有意义（那里才发生了剪裁），
    由 `test_metric_aware_table_protection.py` 覆盖。
    """
    tables = _tables()
    for t in tables:
        if t["name"] == "dim_store":
            t["columns"] = [c for c in t["columns"] if c["name"] != "area_sqm"]
    snapshot = [
        (t["name"], [c["name"] for c in t["columns"]]) for t in tables
    ]

    monkeypatch.setattr(ft_mod, "PromptTemplate", lambda **kwargs: _FakePrompt())
    monkeypatch.setattr(ft_mod, "JsonOutputParser", lambda: _NeverReturnsChain())
    monkeypatch.setattr(ft_mod, "FILTER_TABLE_TIMEOUT_S", 0.05)

    runtime = _FakeRuntime({"llm": _FakeLlm()})
    state = {"query": "坪效", "table_infos": tables,
             "metric_infos": [_sales_per_sqm()]}
    delta = asyncio.run(ft_mod.filter_table(state, runtime))

    after = [(t["name"], [c["name"] for c in t["columns"]])
             for t in delta["table_infos"]]
    assert after == snapshot, "降级必须原样放行，不得增删表或列"
    assert delta["degraded"] == ft_mod.DEGRADED_FILTER_TABLE_TIMEOUT


# ── 二、反证 2：HTTP 层必须自己超时，且不重试 ──────────────────────────────


def test_get_llm_sets_request_timeout_and_zero_retries(monkeypatch):
    """**反证 2**：`get_llm()` 必须带 `request_timeout`，且必须 `max_retries=0`。

    断言的是**传给 init_chat_model 的 kwargs**，不是构造出来的实例属性：
    这样测试不依赖 langchain 内部怎么存这个值，只依赖「我们要求它这样建」。

    为什么 90 这个数字也要断言：它是三条约束夹出来的
    （71 < 90 < 180，且 90 = 180/2）。有人把它改成 300 时，这条测试会红，
    提醒他「护栏已失效，180 秒进程兜底会先到」。

    ⚠️ 为什么必须同时断言 `max_retries == 0`（2026-12-29 实测发现）：
    不传 max_retries 时它是 `None`，而 OpenAI SDK 的默认值是**重试 2 次**
    （共 3 次尝试）。初版实现没设它，实测 `request_timeout=5` 对着一个
    永不响应的端点，**16.49 秒**才抛 OpenAITimeoutError（3 × 5s + 退避）。
    换算到 90 秒就是约 270 秒 —— **比 180 秒进程预算还长，护栏彻底失效**。
    补上 `max_retries=0` 后重测为 **5.12 秒**，精确命中。
    所以这条断言不是为了「配置整洁」，是为了护栏真的能生效。
    """
    from app.agent import llm as llm_mod

    captured = {}

    def _fake_init(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(llm_mod, "init_chat_model", _fake_init)
    # 绕过「必须配 key」的快速失败
    monkeypatch.setattr(llm_mod.app_config.llm, "api_key", "sk-test", raising=False)

    llm_mod.get_llm()

    assert "request_timeout" in captured, "必须显式设 request_timeout（默认 None = 无限等待）"
    assert captured["request_timeout"] == 90
    assert captured["request_timeout"] == llm_mod.LLM_REQUEST_TIMEOUT_S
    # 关键：重试必须为 0，否则 N 倍放大撞穿进程预算（实测 16.49s vs 5.12s）
    assert captured.get("max_retries") == 0, (
        "MUST 显式设 max_retries=0：SDK 默认重试 2 次，90s × 3 ≈ 270s "
        "会超过 180s 进程预算，护栏失效"
    )


def test_request_timeout_times_retries_must_fit_process_budget():
    """`request_timeout × (1 + max_retries)` 必须 < 进程总预算。

    这条是上一条的「为什么」：它把「护栏失效」写成可计算的不等式。
    单看 request_timeout < 180 是不够的——乘上重试次数才是真实的最坏耗时。
    """
    from app.agent.llm import LLM_REQUEST_TIMEOUT_S
    from app.services.query_service import _TOTAL_TIMEOUT

    # 读真实配置，而不是假设 max_retries=0
    import inspect
    src = inspect.getsource(__import__("app.agent.llm", fromlist=["get_llm"]).get_llm)
    retries = 0 if '"max_retries": 0' in src else 2  # 2 = SDK 默认

    worst = LLM_REQUEST_TIMEOUT_S * (1 + retries)
    assert worst < _TOTAL_TIMEOUT, (
        f"最坏耗时 {worst}s（{LLM_REQUEST_TIMEOUT_S}s × {1 + retries} 次尝试）"
        f" 超过进程预算 {_TOTAL_TIMEOUT}s——护栏永不触发"
    )


def test_request_timeout_leaves_room_for_remaining_nodes():
    """90 秒必须 < 180 秒进程预算的一半以上，否则后续节点跑不完。

    单纯断言 90 < 180 太弱（179 也满足，但那等于没留余量）。
    这里断言「用掉不超过一半预算」，把「留余量」这件事变成可测的。
    """
    from app.agent.llm import LLM_REQUEST_TIMEOUT_S
    from app.services.query_service import _TOTAL_TIMEOUT

    assert LLM_REQUEST_TIMEOUT_S < _TOTAL_TIMEOUT, "护栏必须严格小于进程总预算"
    assert LLM_REQUEST_TIMEOUT_S <= _TOTAL_TIMEOUT / 2, \
        f"一个节点超时最多用掉一半预算，实际 {LLM_REQUEST_TIMEOUT_S}/{_TOTAL_TIMEOUT}"


def test_filter_table_timeout_is_below_process_budget():
    """`filter_table` 的 60 秒必须显著小于 180 秒，这样后面还有节点能跑。"""
    from app.services.query_service import _TOTAL_TIMEOUT

    assert ft_mod.FILTER_TABLE_TIMEOUT_S == 60
    assert ft_mod.FILTER_TABLE_TIMEOUT_S < _TOTAL_TIMEOUT


# ── 三、不静默：三个可观测面必须同时存在 ───────────────────────────────────


def test_degrade_is_not_silent_three_facets(monkeypatch):
    """降级必须同时产生三个可观测面，缺任一项即「静默用全表」。

    这条测的是**契约的存在性**，而不是某一次行为：它检查
    ① stage 帧文案在代码里 ② `degraded` 键在返回里 ③ 常量名被评测侧引用。
    ③ 用「run_eval 里出现了这个常量对应的字符串」来验——因为评测侧是用
    `rec.get('degraded')` 读的，读的正是这里写进去的那个值。
    """
    delta, writer, _ = _run_with_chain(monkeypatch, _NeverReturnsChain())
    stages = [e.get("stage") for e in writer.events if isinstance(e, dict)]

    # ① stage 帧
    assert any("表筛选超时" in (s or "") for s in stages)
    # ② state 标记
    assert delta.get("degraded") == "filter_table_timeout"

    # ③ 评测侧确实读它并计 DEGRADED
    root = pathlib.Path(__file__).resolve().parents[1]
    eval_src = (root / "eval" / "run_eval.py").read_text(encoding="utf-8")
    assert "round_degraded" in eval_src, "评测必须逐轮收集降级原因"
    assert "DEGRADED" in eval_src, "评测必须打 DEGRADED 标记"
    assert "降级轮次" in eval_src, "报告必须打印降级轮次数"


def test_audit_records_degraded_without_changing_outcome():
    """审计的 `degraded` 字段存在，且**不影响 outcome**。

    为什么这条重要：降级后这一轮结果是正常的（只是多带了几张表）。
    若审计把 outcome 改掉，本来正确的答案会在审计里显形为异常——
    正是 eval-contract「工具故障 MUST NOT 伪装成被测对象失败」要防的事。
    """
    import inspect

    from app.core import audit as audit_mod

    sig = inspect.signature(audit_mod.audit)
    assert "degraded" in sig.parameters
    assert sig.parameters["degraded"].default is None

    src = inspect.getsource(audit_mod.audit)
    assert '"degraded": degraded or None' in src
    # 反向断言：outcome 仍由调用方传入的那个变量写，没有被 degraded 影响
    assert '"outcome": outcome' in src


def test_query_service_passes_degraded_through():
    """service 必须从 state 读 `degraded` 并传给 audit——否则标记永远写不出去。"""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    src = (root / "app" / "services" / "query_service.py").read_text(encoding="utf-8")
    assert 'degraded=values.get("degraded")' in src


# ── 四、降级不改变 NORMAL 路径 ───────────────────────────────────────────


def test_normal_path_has_no_degraded_mark(monkeypatch):
    """LLM 正常返回时 MUST NOT 出现 `degraded` 键——降级不能污染正常路径。"""

    class _OkChain:
        async def ainvoke(self, inputs):
            return {"ads_store_month": ["store_id", "month_key", "gmv"]}

    delta, writer, _ = _run_with_chain(monkeypatch, _OkChain())
    assert "degraded" not in delta or delta["degraded"] is None
    stages = [e.get("stage") for e in writer.events if isinstance(e, dict)]
    assert not any("超时" in (s or "") for s in stages), "正常路径不该出现超时提示"
    # 正常路径确实剪了表
    names = [t["name"] for t in delta["table_infos"]]
    assert names == ["ads_store_month"]


def test_no_silent_swallow_of_non_timeout_errors(monkeypatch):
    """非超时异常 MUST NOT 被降级分支吞掉——那会把真错误伪装成「降级」。

    降级只针对 TimeoutError。LLM 返回结构错误、连接错误等必须照原样上抛，
    否则 C22 那类「数值列不对」的真实模型错误会被记成 DEGRADED。
    """

    class _BoomChain:
        async def ainvoke(self, inputs):
            raise ValueError("LLM 返回了非 JSON")

    monkeypatch.setattr(ft_mod, "PromptTemplate", lambda **kwargs: _FakePrompt())
    monkeypatch.setattr(ft_mod, "JsonOutputParser", lambda: _BoomChain())
    monkeypatch.setattr(ft_mod, "FILTER_TABLE_TIMEOUT_S", 0.05)

    runtime = _FakeRuntime({"llm": _FakeLlm()})
    state = {"query": "q", "table_infos": _tables(), "metric_infos": []}
    with pytest.raises(ValueError):
        asyncio.run(ft_mod.filter_table(state, runtime))


# ── 五、降级轮必须退出判定分母（不只是打标记）─────────────────────────────
#
# 这一组是 2026-12-29 全量 ×3 跑出来的缺陷补测。当时的实现只给降级轮加了个
# `[DEGRADED:xxx]` 后缀，**判定照旧把它算作通过轮**。结果：
#   C38 `[PASS] ... (r0, 65.1s) [DEGRADED:filter_table_timeout] 实际为空`
# 那一轮降级后没剪表、答案为空，却因为 judge 是 empty 而判 PASS，
# 日志主标记仍是 PASS——读的人以为正常路径跑通了。标记与判定不一致，
# 等于把降级伪装成通过，正是 spec「MUST NOT 计为 PASS」要防的事。


def _agg_mod():
    """按路径加载 run_eval（它不是包内模块），与 test_aggregate.py 同一手法。"""
    import importlib.util
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "_run_eval_for_degrade", root / "eval" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _case(cid="C01"):
    return {"id": cid, "category": "chain", "question": "q",
            "judge": "empty", "known_fail": False}


def _round(passed, degraded=None):
    return {"passed": passed, "detail": "d", "sql": None, "expected": None,
            "actual": None, "elapsed": 1.0, "degraded": degraded}


def _merge(rounds):
    """rounds: list[dict] → 聚合后的第一条记录。"""
    all_rounds = [{"C01": r} for r in rounds]
    merged = _agg_mod()._aggregate(all_rounds, [_case()])
    assert len(merged) == 1
    return merged[0]


def test_degraded_round_is_excluded_from_verdict():
    """降级轮 MUST 退出判定分母：2 轮降级 + 1 轮通过，按「1/1 有效轮」判通过。

    若把降级轮当失败算，会变成 1/3 → 不过（把端点抖动读成模型退步）；
    若把降级轮当通过算，会变成 3/3 → 每条每轮全过（把未验证读成稳定）。
    两种都是错的，正确答案是从分母里拿掉。
    """
    rec = _merge([
        _round(True, degraded=None),
        _round(False, degraded="filter_table_timeout"),
        _round(False, degraded="filter_table_timeout"),
    ])
    assert rec["passed"] is True, "唯一有效轮通过 → 应当通过"
    assert rec["valid_runs"] == 1
    assert rec["runs"] == 3
    # 原始逐轮结果原样保留，供复盘
    assert rec["round_marks"] == [True, False, False]


def test_all_rounds_degraded_is_unverified_not_pass_not_fail():
    """全轮降级 → `passed is None`（第三态），既不是 True 也不是 False。

    ⚠️ 这一条是本次缺陷的核心：初版这里返回 True（因为 judge 是 empty 而
    降级后的空结果恰好判过），把「没验证成」写成了「通过了」。
    """
    rec = _merge([
        _round(True, degraded="filter_table_timeout"),
        _round(True, degraded="filter_table_timeout"),
        _round(True, degraded="filter_table_timeout"),
    ])
    assert rec["passed"] is None, "全轮降级必须是不确定（None），不能是 True"
    assert rec["valid_runs"] == 0


def test_degraded_round_does_not_break_normal_majority():
    """不降级时的多数投票判据保持不变（回归保护）。"""
    rec = _merge([_round(True), _round(True), _round(False)])
    assert rec["passed"] is True
    assert rec["valid_runs"] == 3
    assert rec["flaky"] is True


def test_degraded_round_is_not_counted_as_flaky_evidence():
    """降级轮不能充当 flaky 证据：1 过 1 降级 → 通过且**不** flaky。

    flaky 的语义是「时好时坏」，降级是「有一轮没验」，两件事不能混。
    """
    rec = _merge([_round(True), _round(False, degraded="filter_table_timeout")])
    assert rec["passed"] is True
    assert rec["flaky"] is False


def test_report_counts_degraded_cases_in_third_bucket(capsys):
    """报告层三态分开：pass@k 分母排除全轮降级条目，并单独打印「未测」条数。"""
    mod = _agg_mod()
    a = _merge([_round(True), _round(True)])
    b = _merge([_round(True, degraded="filter_table_timeout")])
    # 造一条 known_fail，确认它也不进分母（既有口径不变）
    c = _merge([_round(True)])
    c["known_fail"] = True
    mod._print_capability_report([a, b, c], runs=2)
    out = capsys.readouterr().out
    # 2 条 guard，其中 b 全轮降级 → pass@2 分母是 1
    assert "pass@2 = 1/1" in out
    assert "未测" in out and "C01" in out


def test_trust_check_excludes_degraded_round_from_round_rate(capsys):
    """逐轮通过率的分母 MUST 扣掉该轮的降级条数。

    为什么单测这条（2026-12-29 缺陷注入 D 发现）：把 `judged_per_round[i] -= 1`
    删掉后，全部 16 条测试仍然绿——说明「逐轮分母」这条路径原本没有任何
    测试。而它恰恰是最容易被读错的一个数：降级轮留在分母里就被算成「没过」，
    于是「端点抖动」在报告里长得和「模型退步」一模一样。

    场景：3 条用例 × 2 轮。r1 有 2 条降级，其中 1 条降级前是过的。
    正确口径：r1 有效 1 条、过 1 条 → 100%。
    错误口径（不扣降级）：r1 显示 1/3 = 33.3%，看上去掉队 66pp。
    """
    mod = _agg_mod()

    def mk(cid, marks, degs):
        return {"id": cid, "passed": marks[0], "round_marks": marks,
                "round_details": ["d", "d"], "round_degraded": degs,
                "flaky": False, "known_fail": False, "category": "chain",
                "question": "q", "judge": "empty"}

    guard = [
        mk("C01", [True, True], [None, None]),
        mk("C02", [True, False], [None, "filter_table_timeout"]),   # 降级前是过
        mk("C03", [False, False], [None, "filter_table_timeout"]),
    ]
    mod._print_trust_check(guard, runs=2)
    out = capsys.readouterr().out
    # r0: 3 条全有效，2 过 → 2/3
    assert "r0 2/3" in out, f"r0 分母应为 3（无降级）：{out}"
    # r1: C02/C03 降级 → 只剩 C01 有效，且它过了 → 1/1 = 100%
    assert "r1 1/1(100.0%)" in out, f"r1 分母应为 1（扣掉 2 条降级）：{out}"


# ── 六、两个能力口径对降级的处理必须不同（2026-12-29 统一口径）──────────
#
# 统一前的矛盾：各轮通过率已把降级轮剔出分母（40/41/39），但 pass^k 仍用
# `all(round_marks)`——而降级轮的 marks 是 True，于是「未验证」被当成「已验证」。
# 实测：3 条降级用例全被算成全过，pass^3 = 37/41；诚实的数是 34/38。
#
# 现在两条口径各自写明：
#   pass@k  不剔除降级（降级后仍给了答案，算一次尝试）
#   pass^k  剔除任何含降级轮的用例（「每轮全过」要求每轮都验证成「过」）


def _mk(cid, marks, degs):
    """按 _aggregate 的输出形状造一条记录。"""
    return {"id": cid, "passed": False, "round_marks": marks,
            "round_details": ["d"] * len(marks), "round_degraded": degs,
            "flaky": False, "known_fail": False, "category": "chain",
            "question": "q", "judge": "exact",
            # _print_report 末尾要算耗时分布，缺这个键会 KeyError
            "elapsed": 1.0, "expected": 1, "actual": 1, "sql": None}


def _report(capsys, guard, runs=3):
    _agg_mod()._print_capability_report(guard, runs=runs)
    return capsys.readouterr().out


def test_pass_caret_excludes_case_with_any_degraded_round(capsys):
    """**反证 A**：「降级 + 该轮通过」必须进「未测」，不进 pass^3。

    这是本次统一口径要防的核心情形。构造：
      C01 全过（无降级）        → 进 pass^3，计 1
      C02 [True, True, True] 但 r2 降级 → 该轮是「未验证」，不能算全过
    正确：pass^3 = 1/1（C02 剔除），未测 1 条。
    错误（统一前）：pass^3 = 2/2，把 C02 算成全过。
    """
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
        _mk("C02", [True, True, True], [None, None, "filter_table_timeout"]),
    ]
    # C01 的 passed 要置 True 才算通过
    guard[0]["passed"] = True
    guard[1]["passed"] = True
    out = _report(capsys, guard, runs=3)
    assert "pass^3 = 1/1" in out, f"C02 应被剔出 pass^3 分母：{out}"
    assert "已剔除 1 条" in out, out
    assert "未测 = 1 条" in out and "C02" in out, out
    # pass@k 不剔除：两条都算尝试
    assert "pass@3 = 2/2" in out, f"pass@3 不该剔除降级轮：{out}"


def test_pass_caret_excludes_degraded_even_if_that_round_failed(capsys):
    """**反证 B**：「降级 + 该轮失败」同样进「未测」，不该因失败而进 pass^3 分母。

    构造：C01 全过；C02 marks=[True,False,True] 且 r1 降级。
    C02 因降级轮退出 pass^3 → pass^3 = 1/1（不是 1/2）。
    ⚠️ 注意方向：把它留在分母会**压低** pass^3，剔除会**抬高**——
    但两种都不对：它描述的是「没验成」，不该被当成「验失败了」。
    """
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
        _mk("C02", [True, False, True], [None, "filter_table_timeout", None]),
    ]
    guard[0]["passed"] = True
    guard[1]["passed"] = True      # 多数投票仍通过（2/3）
    out = _report(capsys, guard, runs=3)
    assert "pass^3 = 1/1" in out, f"C02 应被剔出 pass^3：{out}"
    assert "未测 = 1 条" in out and "C02" in out, out
    # pass@3 仍把 C02 当一次尝试（它多数投票过了）
    assert "pass@3 = 2/2" in out, out


def test_pass_caret_denominator_matches_printed_note(capsys):
    """分母与「已剔除 N 条」必须自洽：分母 = 总条数 - N。

    这条防的是「只改文案没改分母」——那种情况下两个数会互相矛盾。
    """
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
        _mk("C02", [True, True, False], [None, None, "filter_table_timeout"]),
        _mk("C03", [False, True, True], ["filter_table_timeout", None, None]),
    ]
    guard[0]["passed"] = True
    guard[1]["passed"] = True
    guard[2]["passed"] = True
    out = _report(capsys, guard, runs=3)
    assert "pass^3 = 1/1" in out, out
    assert "已剔除 2 条" in out, out
    assert "未测 = 2 条" in out, out


def test_all_degraded_case_not_in_pass_at_k_either(capsys):
    """全轮降级（passed=None）连 pass@k 也不进——它连一次有效尝试都没有。"""
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
    ]
    guard[0]["passed"] = True
    alledeg = _mk("C02", [True, True, True],
                  ["filter_table_timeout"] * 3)
    alledeg["passed"] = None
    out = _report(capsys, guard + [alledeg], runs=3)
    assert "pass@3 = 1/1" in out, f"全轮降级不该进 pass@3 分母：{out}"
    assert "pass^3 = 1/1" in out, out
    assert "未测 = 1 条" in out and "C02" in out, out


# ── 七、「未测」是独立状态，分 partial / full 两态（2026-12-29 定名）──────
#
# 定名前的毛病：只有「剔除」这个概念，没有「未测」这个状态名。后果是
# pass@k 与 pass^k 为什么分母不同、哪些条目被剔除，只能靠读者自己从两个
# 数字反推。定名后两态各有明确的去留规则：
#   partial（部分未测）→ pass@k 计入、pass^k 剔除
#   full  （全部未测）→ 两者都剔除


def test_untested_split_into_partial_and_full(capsys):
    """报告必须分两行列出 partial / full，且各自点到 id。"""
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
        _mk("C02", [True, True, True], [None, None, "filter_table_timeout"]),  # partial
        _mk("C03", [True, True, True], ["filter_table_timeout"] * 3),          # full
    ]
    guard[0]["passed"] = True
    guard[1]["passed"] = True
    guard[2]["passed"] = None                      # 全轮降级
    out = _report(capsys, guard, runs=3)
    assert "未测 = 2 条" in out, out
    assert "partial" in out and "C02" in out, out
    assert "full" in out and "C03" in out, out
    # C03 是 full → pass@k 也不计入
    assert "pass@3 = 2/2" in out, f"full 不该进 pass@3 分母：{out}"
    assert "pass^3 = 1/1" in out, f"partial+full 都该剔出 pass^3：{out}"


def test_untested_zero_still_printed(capsys):
    """两类都为空时仍须打印「未测 = 0 条」——「没有未测」是要被看见的结论。"""
    guard = [_mk("C01", [True, True, True], [None, None, None])]
    guard[0]["passed"] = True
    out = _report(capsys, guard, runs=3)
    assert "未测 = 0 条" in out, f"零值也必须打印：{out}"
    assert "partial" in out and "无" in out, out
    assert "full" in out and "无" in out, out


def test_full_not_counted_as_failure(capsys):
    """**禁令**：full MUST NOT 计为失败。

    full 的 passed 是 None。若某处用 `not r['passed']` 判失败，它会被
    捞进失败明细——那是把「没测成」当成「测出错了」。这里守的是
    「full 既不在通过侧、也不在失败侧」。
    """
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
        _mk("C02", [True, True, True], ["filter_table_timeout"] * 3),
    ]
    guard[0]["passed"] = True
    guard[1]["passed"] = None
    mod = _agg_mod()
    mod._print_report(guard)
    out_rep = sys_stdout(capsys)
    assert "失败明细" not in out_rep, f"full 不该出现在失败明细：{out_rep}"
    assert "未验证" in out_rep or "未测" in out_rep, out_rep


def test_partial_not_counted_as_pass_in_caret(capsys):
    """**禁令**：partial MUST NOT 在 pass^k 里计为通过。

    这条与前面的反证 A 同向，但守住的是「不得复用 all(round_marks)」这个
    具体实现陷阱：partial 的 marks 全 True，`all()` 会返回 True。
    """
    guard = [
        _mk("C01", [True, True, True], [None, None, None]),
        _mk("C02", [True, True, True], ["filter_table_timeout", None, None]),
    ]
    guard[0]["passed"] = True
    guard[1]["passed"] = True
    out = _report(capsys, guard, runs=3)
    # 若把 partial 计为通过，会写成 pass^3 = 2/2
    assert "pass^3 = 1/1" in out, f"partial 不得计为通过：{out}"
    assert "pass^3 = 2/2" not in out, out


def sys_stdout(capsys):
    return capsys.readouterr().out
