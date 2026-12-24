"""灵犀智能体图组装（graph.py）

组装 18 节点 + 条件分支，编译为全局 graph 对象。

图结构：
    START → guard_intent
          → [blocked_reason / fatal_error 非空] → END（拒绝写入请求，约束 intent-guard）
          → [未拦截] → resolve_scope
          → [fatal_error 非空] → END（未鉴权 / 辖域解析失败，P1 拒绝）
          → [未拦截] → resolve_org
          → [fatal_error 非空] → END（问询范围与辖域完全不相交，P1 拒绝）
          → [未拦截] → resolve_time → plan_analysis
          → [analysis_intent 命中] → inject_scope → validate_sql → execute_sql
          → [未命中] → extract_keywords
          → {recall_column, recall_metric, recall_value}   # 三路并行召回
          → merge_retrieved_info
          → {filter_table, filter_metric}                  # 并行过滤
          → add_extra_context
          → [clarify 非空] → END（指标全不可见，反问而非降级出数）
          → generate_sql → inject_scope
          → [fatal_error 非空] → END（注入失败即拒绝，P1）
          → [未拦截] → validate_sql
          → [blocked_reason 非空] → END（validate_sql 收到 REFUSE）
          → [error is None] → execute_sql → END
          → [error 非 None, retry_count < 3] → correct_sql → inject_scope → validate_sql（循环）
          → [retry_count >= 3] → END（终止，约束 L4）
"""

from langgraph.checkpoint.memory import MemorySaver
from langgraph.constants import END, START
from langgraph.graph import StateGraph

from app.agent.context import DataAgentContext
from app.agent.nodes.add_extra_context import add_extra_context
from app.agent.nodes.correct_sql import MAX_SQL_RETRY, correct_sql
from app.agent.nodes.execute_sql import execute_sql
from app.agent.nodes.extract_keywords import extract_keywords
from app.agent.nodes.filter_metric import filter_metric
from app.agent.nodes.filter_table import filter_table
from app.agent.nodes.generate_sql import generate_sql
from app.agent.nodes.guard_intent import guard_intent
from app.agent.nodes.inject_scope import inject_scope
from app.agent.nodes.merge_retrieved_info import merge_retrieved_info
from app.agent.nodes.plan_analysis import plan_analysis
from app.agent.nodes.recall_column import recall_column
from app.agent.nodes.recall_metric import recall_metric
from app.agent.nodes.recall_value import recall_value
from app.agent.nodes.resolve_org import resolve_org
from app.agent.nodes.resolve_scope import resolve_scope
from app.agent.nodes.resolve_time import resolve_time
from app.agent.nodes.validate_sql import validate_sql
from app.agent.state import DataAgentState


def route_after_guard(state: DataAgentState) -> str:
    """门禁后路由：命中写意图直接结束，否则进入语义槽解析。"""
    if state.get("blocked_reason") or state.get("fatal_error"):
        return END
    return "resolve_scope"


def route_on_fatal(state: DataAgentState) -> str:
    """致命错误路由：有 fatal_error 即终止，不进入后续可重试链路。"""
    return "end" if state.get("fatal_error") else "next"


def route_after_extra_context(state: DataAgentState) -> str:
    """附加上下文后路由：需要反问用户则终止（clarify），否则继续生成 SQL。

    闸门必须放在 filter_table / filter_metric 的并行汇合点之后：
    clarify 只由 filter_metric 写入，而 add_extra_context 同时被 filter_table 触发，
    若把条件边挂在 filter_metric 上，filter_table 仍会把图推到 generate_sql（实测会越权出数）。
    """
    return END if state.get("clarify") else "generate_sql"


def route_after_plan_analysis(state: DataAgentState) -> str:
    """分析意图规划后路由：命中固定模板则直奔注入，否则走常规召回链路。

    命中时去 `inject_scope` 而**不是** `validate_sql`：模板 SQL 尚未注入辖域，
    跳过 inject_scope 就等于让一个越权 SQL 直达执行层（违反铁律 P1）。
    走 inject_scope 后仍会经过 validate_sql，静态守卫与 EXPLAIN 一道不少。

    `clarify` 优先于 `sql`（M4 第 5 步）：离群分支在组太小的时候
    **只写 clarify、不写 sql**，此时必须 END，否则会带着 sql=None
    继续走到 inject_scope。两个条件互斥（不会同时写），但判定顺序
    写成「先 clarify」是为了让「clarify 即终止」这条不变式在一处可读。
    """
    if state.get("clarify"):
        return END
    return "inject_scope" if state.get("sql") else "extract_keywords"


def decide_next_node(state: DataAgentState) -> str:
    """条件路由：根据 error 与 retry_count 决定 validate_sql 后的去向。"""
    if state.get("blocked_reason"):
        return END  # 写意图拦截（含 REFUSE 兜底），不重试、不纠正
    if state.get("error") is None:
        return "execute_sql"
    if state.get("retry_count", 0) >= MAX_SQL_RETRY:
        return END  # 约束 L4：达到重试上限，终止
    return "correct_sql"


def build_graph():
    """构建并编译智能体图。"""
    graph_builder = StateGraph(
        state_schema=DataAgentState, context_schema=DataAgentContext
    )

    # 添加节点
    graph_builder.add_node("guard_intent", guard_intent)
    graph_builder.add_node("resolve_scope", resolve_scope)
    graph_builder.add_node("resolve_org", resolve_org)
    graph_builder.add_node("resolve_time", resolve_time)
    graph_builder.add_node("plan_analysis", plan_analysis)
    graph_builder.add_node("extract_keywords", extract_keywords)
    graph_builder.add_node("recall_column", recall_column)
    graph_builder.add_node("recall_metric", recall_metric)
    graph_builder.add_node("recall_value", recall_value)
    graph_builder.add_node("merge_retrieved_info", merge_retrieved_info)
    graph_builder.add_node("filter_table", filter_table)
    graph_builder.add_node("filter_metric", filter_metric)
    graph_builder.add_node("add_extra_context", add_extra_context)
    graph_builder.add_node("generate_sql", generate_sql)
    graph_builder.add_node("inject_scope", inject_scope)
    graph_builder.add_node("validate_sql", validate_sql)
    graph_builder.add_node("correct_sql", correct_sql)
    graph_builder.add_node("execute_sql", execute_sql)

    # 边：入口 → 意图门禁 →（未拦截）辖域解析 → 组织解析 → 时间解析 → 关键词抽取
    graph_builder.add_edge(START, "guard_intent")
    graph_builder.add_conditional_edges(
        "guard_intent",
        route_after_guard,
        {"resolve_scope": "resolve_scope", END: END},
    )
    graph_builder.add_conditional_edges(
        "resolve_scope",
        route_on_fatal,
        {"end": END, "next": "resolve_org"},
    )
    graph_builder.add_conditional_edges(
        "resolve_org",
        route_on_fatal,
        {"end": END, "next": "resolve_time"},
    )
    graph_builder.add_edge("resolve_time", "plan_analysis")
    graph_builder.add_conditional_edges(
        "plan_analysis",
        route_after_plan_analysis,
        {
            "inject_scope": "inject_scope",
            "extract_keywords": "extract_keywords",
            END: END,
        },
    )
    graph_builder.add_edge("extract_keywords", "recall_column")
    graph_builder.add_edge("extract_keywords", "recall_metric")
    graph_builder.add_edge("extract_keywords", "recall_value")

    # 三路召回 → 合并
    graph_builder.add_edge("recall_column", "merge_retrieved_info")
    graph_builder.add_edge("recall_metric", "merge_retrieved_info")
    graph_builder.add_edge("recall_value", "merge_retrieved_info")

    # 合并 → 并行过滤
    graph_builder.add_edge("merge_retrieved_info", "filter_table")
    graph_builder.add_edge("merge_retrieved_info", "filter_metric")

    # 过滤 → 附加上下文
    graph_builder.add_edge("filter_table", "add_extra_context")
    graph_builder.add_edge("filter_metric", "add_extra_context")

    # 附加上下文 →（clarify 反问则终止）→ 生成 SQL → 辖域注入 → 校验
    graph_builder.add_conditional_edges(
        "add_extra_context",
        route_after_extra_context,
        {"generate_sql": "generate_sql", END: END},
    )
    graph_builder.add_edge("generate_sql", "inject_scope")
    graph_builder.add_conditional_edges(
        "inject_scope",
        route_on_fatal,
        {"end": END, "next": "validate_sql"},
    )

    # 条件分支：校验后根据 error / retry_count 路由
    graph_builder.add_conditional_edges(
        "validate_sql",
        decide_next_node,
        {"execute_sql": "execute_sql", "correct_sql": "correct_sql", END: END},
    )

    # 纠错循环：correct_sql → validate_sql
    graph_builder.add_edge("correct_sql", "inject_scope")

    # 执行 → 结束
    graph_builder.add_edge("execute_sql", END)

    # 编译图，注入 MemorySaver 做多轮对话记忆（升级二）
    memory_saver = MemorySaver()
    return graph_builder.compile(checkpointer=memory_saver)


# 全局图对象
graph = build_graph()
