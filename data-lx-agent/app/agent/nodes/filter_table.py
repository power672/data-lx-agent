"""表过滤节点（filter_table）

LLM 根据用户问题过滤候选表与字段，保留真正相关的表/字段。

**表保护（metric-aware-table-protection）**：LLM 过滤之后，再按候选指标的
`relevant_columns` 做一次**确定性**的「补回」。原因是 LLM 选表时看不见指标口径，
它会按「坪效 = GMV ÷ 面积」的直觉把 `dws_store_day` 剪掉，只留
`ads_store_month` + `dim_store` —— 而 `ads_store_month` 没有 `date_id` 列，
坪效的天数分母就无列可算。实测 26 轮里每轮都这么剪，C26 只有靠模型
**违抗**表清单去硬写 `dws_store_day` 才对。
"""

import asyncio
import copy

import yaml
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt

# 本节点 LLM 调用的单步超时（秒）。超时后**降级为不剪表**，不让整轮失败。
#
# 为什么需要（2026-12-29）：本节点是整条链**最慢的 LLM 节点**，却和别的节点
# 一样没有任何单步超时。一次端点抖动就让 C18/C40 各烧掉 175 秒后被 180 秒
# 进程兜底掐断，那一轮既没答案也没诊断（审计 sql_hash=null）。
#
# 单节点实测（2026-12-29，537 个未降级样本）：
# **P50 6.54s / P90 24.66s / max 58.55s**。
# 60s 阈值 = P90 的 **2.4 倍**，且 537 次正常调用里仅 1 次达 58.55s
# → 阈值从未误伤。
#
# ⚠️ 此处曾写「历史 P50 20~40 秒」，那个数是**误用了 `elapsed`（整条查询耗时，
# runs=1 的 P50 = 16.78s）**当成单节点耗时，不是轮次累加。
# 两者不是同一个口径：`elapsed` 是「QueryService.query 全程」，
# `filter_table` 只是其中一步。
#
# 为什么是 60：见上（P90 的 2.4 倍，且从未误伤）；同时必须显著小于进程预算
# 180（60 < 180），这样后面还有 generate_sql + execute_sql 也跑得完。
#
# 为什么降级而不是失败：本节点只做「收敛」——把候选表剪到真正相关的几张，
# 目的是省 token、少噪音。不剪的后果是 prompt 里表多一些（略慢、略贵），
# 而失败的后果是**整轮无结果**。宁可多给，不可不给。
FILTER_TABLE_TIMEOUT_S = 60

# 降级原因码。写进 state.degraded → 审计 degraded 字段 → 评测 DEGRADED 计数。
# 三者缺一即「静默用全表」，属实现缺陷（spec 的 Scenario「不静默使用全表」）。
DEGRADED_FILTER_TABLE_TIMEOUT = "filter_table_timeout"


def protected_tables_from_metrics(metric_infos: list[dict]) -> dict[str, set[str]]:
    """从候选指标的 `relevant_columns` 算出「不得被剪」的表 → 列集合。

    `relevant_columns` 的元素是 `"表.列"` 形式（实测 24 条指标全部如此）。
    取**倒数第二段**作表名而不是第一段：口径里出现过 `dw.dim_store` 这种带
    schema 前缀的三段写法，第一段会是 `dw`。

    刻意不做任何「这列有没有用」的判断——判断权留给下一个节点。本函数的
    唯一职责是**照单全收**，确定性来自「不做语义推理」。
    """
    protected: dict[str, set[str]] = {}
    for metric in metric_infos or []:
        for ref in metric.get("relevant_columns") or []:
            parts = [p for p in str(ref).split(".") if p]
            if len(parts) < 2:
                # 只有表名没有列名（如 "fact_order"）时无法定位列，但表仍应受保护。
                # 用一个空列集合表示「整表受保护、列不额外要求」。
                if len(parts) == 1:
                    protected.setdefault(parts[0], set())
                continue
            protected.setdefault(parts[-2], set()).add(parts[-1])
    return protected


def apply_table_protection(
    table_infos: list[dict],
    original_by_name: dict[str, dict],
    protected: dict[str, set[str]],
) -> tuple[list[str], list[str], list[str]]:
    """把受保护的表/列补回 `table_infos`（**原地**修改）。

    两条规则，都只看 `relevant_columns`，不看模型输出：

    1. **整表恢复**：受保护的表被 LLM 整个剪掉了 → 用召回时的原貌加回
       （列已经过 `merge_retrieved_info` 的可见性过滤，加回是安全的）。
    2. **补列**：受保护的表还在，但它被 `relevant_columns` 点名的列被剪掉了
       → 只补这些列（不从原貌整列恢复，避免把 LLM 主动排除的噪音列带回来）。

    返回 `(整表恢复的表名, 补了列的表名, 召回到不了的表名)`。
    第三项不是错误——它说明召回层就没取到这张表，只能记日志，不能凭空造表。
    """
    restored_tables: list[str] = []
    patched_columns: list[str] = []
    missing_tables: list[str] = []

    present = {t["name"] for t in table_infos}

    # 规则 1：整表恢复
    for name in protected:
        if name in present:
            continue
        if name not in original_by_name:
            missing_tables.append(name)
            continue
        table_infos.append(original_by_name[name])
        present.add(name)
        restored_tables.append(name)

    # 规则 2：补列（按原貌的列顺序补，保证 prompt 里列序稳定）
    for table in table_infos:
        need = protected.get(table["name"])
        if not need:
            continue
        have = {c["name"] for c in table["columns"]}
        if need <= have:
            continue
        source = {c["name"]: c for c in original_by_name[table["name"]]["columns"]}
        added = False
        for original_column in original_by_name[table["name"]]["columns"]:
            name = original_column["name"]
            if name in need and name not in have:
                table["columns"].append(source[name])
                added = True
        if added:
            patched_columns.append(table["name"])

    return restored_tables, patched_columns, missing_tables


async def filter_table(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """过滤表与字段，再按指标口径做确定性表保护。"""
    writer = runtime.stream_writer
    writer({"stage": "按需过滤表"})

    query = state["query"]
    table_infos = state["table_infos"]
    # 本节点此前**从未读 metric_infos**：它的 prompt 只有「问题 + 候选表」，
    # 所以选表时不知道指标口径点名了哪几张表。这里读进来做两件事：
    # ① 渲染给 LLM 看（辅助，让它知道为什么这些表不能剪）；
    # ② 过滤后做确定性补回（兜底，不依赖模型是否遵守）。
    metric_infos = state.get("metric_infos") or []

    # 原貌快照：下面的 LLM 过滤是**原地** remove，若不先深拷贝，
    # 受保护的表被剪掉后连原貌都没了，无从恢复。
    original_by_name = {t["name"]: copy.deepcopy(t) for t in table_infos}

    # 1. LLM 过滤（YAML 序列化，allow_unicode + 不排序，最清晰）
    llm = runtime.context["llm"]
    prompt = PromptTemplate(
        template=load_prompt("filter_table_info"),
        input_variables=["query", "table_infos", "metric_columns"],
    )
    chain = prompt | llm | JsonOutputParser()
    try:
        result = await asyncio.wait_for(
            chain.ainvoke({
                "query": query,
                "table_infos": yaml.dump(table_infos, allow_unicode=True, sort_keys=False),
                "metric_columns": _render_metric_columns(metric_infos),
            }),
            timeout=FILTER_TABLE_TIMEOUT_S,
        )
    except (TimeoutError, asyncio.TimeoutError):
        # ── 降级：不剪表 ────────────────────────────────────────────────
        # 三条可观测性缺一不可（spec: Scenario「不静默使用全表」）：
        #   ① 推 stage 帧（用户侧看得见，而不是卡住不动）
        #   ② 写 state.degraded（→ 审计 degraded 字段，事后可统计）
        #   ③ 评测侧据此计 DEGRADED（不算 PASS 也不算 FAIL）
        # 这里只负责 ① ②，③ 由 eval 读 state 完成。
        logger.warning(
            "filter_table LLM 调用超时 {}s，降级为不剪表（保留全部 {} 张候选表）",
            FILTER_TABLE_TIMEOUT_S, len(table_infos),
        )
        writer({"stage": "表筛选超时，已保留全部候选表"})
        # ⚠️ 这里**刻意不调用** apply_table_protection：本节点到此还没做过任何
        # 剪裁（剪裁发生在下面第 2 步，走不到这里），所以 table_infos 与
        # original_by_name 内容完全一致，两条保护规则（整表恢复 / 补列）
        # 都不可能触发。调用它只会是永远不执行的死代码——死代码会让人误以为
        # 「降级路径也做了保护」，从而在真需要时漏掉该做的事。
        # 表保护仍然生效于正常路径，见下方第 3 步。
        logger.info("降级后的表信息（未剪）：{}", [t["name"] for t in table_infos])
        return {"table_infos": table_infos,
                "degraded": DEGRADED_FILTER_TABLE_TIMEOUT}

    # 防御：result 应为 {表名: [字段名, ...]}
    if not isinstance(result, dict):
        logger.warning("filter_table 返回结构异常：{}", type(result))
        return {"table_infos": table_infos}

    # 2. 按 LLM 结果过滤表与字段（浅拷贝遍历移除）
    for table_info in table_infos[:]:
        if table_info["name"] not in result:
            table_infos.remove(table_info)
        else:
            selected_columns = result[table_info["name"]]
            for column in table_info["columns"][:]:
                if column["name"] not in selected_columns:
                    table_info["columns"].remove(column)

    logger.info("过滤后的表信息：{}", [t["name"] for t in table_infos])

    # 3. 确定性表保护（metric-aware-table-protection）
    #
    # 为什么放在本节点内部而不是新开 `protect_tables` 节点：
    # 它只读 `table_infos` + `metric_infos`、只写 `table_infos`，是 LLM 过滤的
    # **同一个职责**（「决定哪些表进 prompt」）的后半段。新开节点会让图从 18 变 19，
    # 连带 graph-manifest / 探针 / 多处文档数字同步，收益只是多一个名字。
    protected = protected_tables_from_metrics(metric_infos)
    restored, patched, missing = apply_table_protection(
        table_infos, original_by_name, protected
    )
    if restored or patched or missing:
        logger.info(
            "表保护：整表恢复={} 补列={} 召回到不了={}",
            restored, patched, missing,
        )
    logger.info("保护后的表信息：{}", [t["name"] for t in table_infos])
    return {"table_infos": table_infos}


def _render_metric_columns(metric_infos: list[dict]) -> str:
    """把「指标 → 口径点名的表.列」渲染成一段给 LLM 看的提示。

    这是**辅助**，不是兜底：模型看懂了会更愿意保留这些表，看不懂也有
    `apply_table_protection` 补回。刻意写成「必须保留」而不是「建议保留」，
    但真正的保证不在措辞里。
    """
    protected = protected_tables_from_metrics(metric_infos)
    if not protected:
        return "（本次没有命中任何指标，按用户问题自行判断）"

    lines = []
    for metric in metric_infos:
        columns = metric.get("relevant_columns") or []
        if not columns:
            continue
        lines.append(
            f"- {metric.get('name', '')} 的口径依赖：{'、'.join(columns)}"
        )
    if not lines:
        return "（本次没有命中任何指标，按用户问题自行判断）"

    tables = "、".join(sorted(protected))
    return (
        "\n".join(lines)
        + f"\n\n⚠️ 上列的表（{tables}）是指标口径的组成部分，"
        "**必须保留在结果里**，即使你认为单凭用户问题它们不重要。"
    )
