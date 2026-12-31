"""结构化口径送达模型（metric-formula-to-agent）

覆盖三处改动：

1. **payload**：`_convert_metric_info_to_qdrant` 把 `metric_info.formula` 写进 payload；
   空值时不写这个键（而不是写 `None`）。
2. **state**：`MetricInfoState.formula` 是 `NotRequired`——旧 payload 没这个键时
   转换函数不得 KeyError。
3. **prompt**：`format_metric_infos` 输出「名称 / 说明 / 口径」三行；
   「天数分母」警告**只在** formula 同时含 `COUNT(DISTINCT` 与 `date` 时出现。

为什么需要第 3 条那两个反例（AOV、ytd）：警告若挂到无关指标上，
模型会把它当模板噪音开始忽略——这是本变更自己引入的风险（见 proposal）。
"""

from app.agent.nodes.generate_sql import _needs_date_warning, format_metric_infos
from app.agent.nodes.merge_retrieved_info import convert_metric_info_from_qdrant_to_state
from app.services.meta_knowledge_service import MetaKnowledgeService


class _FakeMetric:
    """只带 `_convert_metric_info_to_qdrant` 用到的字段。"""

    def __init__(self, name, formula):
        self.id = name
        self.name = name
        self.description = f"{name} 的说明"
        self.relevant_columns = [f"fact_order.{name}"]
        self.alias = [name]
        self.formula = formula


# ── 一、payload ────────────────────────────────────────────────────────────


def test_formula_goes_into_payload():
    """有 formula → payload 里是**同一个字符串**，不是重新拼的。"""
    formula = "SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)"
    payload = MetaKnowledgeService._convert_metric_info_to_qdrant(
        _FakeMetric("sales_per_sqm", formula)
    )
    assert payload["formula"] == formula


def test_empty_formula_omits_key_instead_of_writing_none():
    """空 formula → **不写这个键**。

    若写成 `"formula": None`，下游就要同时处理「有键无值」与「无键」两种空，
    而这两种在 payload 里本该是同一种状态。判据是「键不在」，不是「值为 None」。
    """
    for empty in (None, "", "   "):
        payload = MetaKnowledgeService._convert_metric_info_to_qdrant(
            _FakeMetric("sell_through_rate", empty)
        )
        assert "formula" not in payload, f"formula={empty!r} 不应写入键"


def test_payload_keeps_other_five_fields_unchanged():
    """加 formula 不得挤掉原有 5 个键（这是本变更唯一的 payload 改动）。"""
    payload = MetaKnowledgeService._convert_metric_info_to_qdrant(
        _FakeMetric("GMV", "SUM(fact_order.order_amount)")
    )
    assert set(payload) == {
        "id", "name", "description", "relevant_columns", "alias", "formula",
    }


# ── 二、state ──────────────────────────────────────────────────────────────


def test_old_payload_without_formula_does_not_keyerror():
    """**回归防线**：旧 payload（重建知识库之前写入的）没有 formula 键。

    这条不是假想——本键是后加的，任何「改了代码但没重建知识库」的实例
    都会走到这里。KeyError 会让整条问数链路 500，所以用 `.get()` 而不是 `[]`。
    """
    old_payload = {
        "name": "store_month_rank",
        "description": "店均月销排名。",
        "relevant_columns": [],
        "alias": [],
    }
    state = convert_metric_info_from_qdrant_to_state(old_payload)
    assert state["name"] == "store_month_rank"
    assert "formula" not in state, "无 formula 时不该写这个键（不写字面 None）"


def test_formula_is_passed_through_to_state():
    payload = {
        "name": "sales_per_sqm",
        "description": "日均坪效。",
        "relevant_columns": [],
        "alias": [],
        "formula": "SUM(gmv)/COUNT(DISTINCT date_id)",
    }
    state = convert_metric_info_from_qdrant_to_state(payload)
    assert state["formula"] == "SUM(gmv)/COUNT(DISTINCT date_id)"


def test_empty_formula_in_payload_also_omits_key():
    """payload 里是空串（理论上不会出现，但读侧不该假设写侧的规整）。"""
    state = convert_metric_info_from_qdrant_to_state({
        "name": "x", "description": "d", "relevant_columns": [], "alias": [],
        "formula": "",
    })
    assert "formula" not in state


# ── 三、prompt 渲染 ────────────────────────────────────────────────────────


def test_renders_three_lines_when_formula_present():
    text = format_metric_infos([{
        "name": "store_daily_avg_gmv",
        "description": "单店日均 GMV，单位元，粒度日/月。",
        "relevant_columns": [], "alias": [],
        "formula": (
            "SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.store_id)"
            "/COUNT(DISTINCT dws_store_day.date_id)"
        ),
    }])
    assert "- store_daily_avg_gmv" in text
    assert "说明：单店日均 GMV，单位元，粒度日/月。" in text
    assert "口径：SUM(dws_store_day.gmv)/" in text
    assert "COUNT(" in text


def test_no_formula_means_no_kou_jing_line():
    """无 formula → 一行「口径：」都不出现，更不得出现 `口径：None`。"""
    text = format_metric_infos([{
        "name": "store_month_rank",
        "description": "店均月销排名。",
        "relevant_columns": [], "alias": [],
    }])
    assert "口径" not in text
    assert "None" not in text


def test_date_denominator_warning_fires_for_day_based_metric():
    """坪效（分母按天数）→ 必须挂警告。"""
    text = format_metric_infos([{
        "name": "sales_per_sqm",
        "description": "日均坪效。",
        "relevant_columns": [], "alias": [],
        "formula": (
            "SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)"
            "/(SELECT SUM(dw.dim_store.area_sqm) FROM dw.dim_store WHERE dw.dim_store.store_id IN "
            "(SELECT DISTINCT store_id FROM dw.dws_store_day WHERE date_id BETWEEN 本期起 AND 本期止))"
        ),
    }])
    assert "COUNT(DISTINCT date_id)" in text
    assert "DAY(LAST_DAY" in text


def test_date_denominator_warning_not_fired_for_other_count_distinct():
    """**AOV / 连带率 / 会员渗透率都不该挂**——它们按订单或会员去重，与天数无关。

    这条是防「警告泛滥」的。若判据只看 `COUNT(DISTINCT`，24 个指标里 7 条都会挂，
    模型会开始忽略它，本变更就变成纯噪音。
    """
    assert not _needs_date_warning(
        "SUM(fact_order.order_amount)/COUNT(DISTINCT fact_order.order_id)"
    )
    assert not _needs_date_warning(
        "SUM(fact_order.order_qty)/COUNT(DISTINCT fact_order.order_id)"
    )
    assert not _needs_date_warning(
        "COUNT(DISTINCT CASE WHEN fact_order.member_id IS NOT NULL "
        "THEN fact_order.order_id END)/COUNT(DISTINCT fact_order.order_id)"
    )


def test_date_denominator_warning_not_fired_for_date_without_count():
    """`ytd` 有 date_id 但没有 COUNT(DISTINCT → 不挂（它没有天数分母）。"""
    assert not _needs_date_warning(
        "SUM(fact_order.order_amount) WHERE date_id BETWEEN 年初 AND 今日"
    )


def test_empty_metric_list_does_not_render_none():
    """`filter_metric` 可能把指标全剔（明细类问句），此时 prompt 不能出现 None。"""
    text = format_metric_infos([])
    assert "None" not in text
    assert text != ""
