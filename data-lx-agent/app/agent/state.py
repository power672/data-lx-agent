"""灵犀智能体图状态定义（约束 L1：强类型 TypedDict）

State = 图运行过程中实时更新的「流动数据」。
所有字段强类型，禁止裸 dict / Any。
"""

from typing import NotRequired, Optional, TypedDict

from app.agent.access_plan import AccessPlan
from app.core.auth import Identity
from app.models.es.value_info_es import ValueInfoEs
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant


class ColumnInfoState(TypedDict):
    name: str
    type: str
    role: str
    examples: list
    description: str
    alias: list[str]


class TableInfoState(TypedDict):
    name: str
    role: str
    description: str
    columns: list[ColumnInfoState]


class MetricInfoState(TypedDict):
    name: str
    description: str
    relevant_columns: list[str]
    alias: list[str]
    # 结构化口径（metric-formula-to-agent）：`metric_info.formula` 的直传，
    # 让 generate_sql 的 prompt 里能出现「口径：SUM(...)/COUNT(DISTINCT ...)」，
    # 而不只是 description 里的一段散文。
    #
    # NotRequired 有两个独立理由，缺一不可：
    #   ① 旧 Qdrant payload 没有这个键（本字段是后加的），读时不能 KeyError；
    #   ② formula 在 metric_info 表里可空，24 条里有几条本来就无可用公式。
    formula: NotRequired[str]


class DateInfoState(TypedDict):
    date: str
    weekday: str
    quarter: str


class DBInfoState(TypedDict):
    dialect: str
    version: str


class OrgScopeState(TypedDict):
    org_id: str
    org_name: str
    org_type: str
    level: int
    path_prefix: str
    matched_by: str


class TimeRangeState(TypedDict):
    granularity: str
    week_key: Optional[str]
    month_key: Optional[str]
    year_key: Optional[int]
    start: int
    end: int
    compare_with: Optional[str]


class DataAgentState(TypedDict):
    query: str                              # 用户查询
    keywords: list[str]                     # 提取关键字列表
    retrieved_columns: list[ColumnInfoQdrant]   # 召回列信息
    retrieved_metrics: list[MetricInfoQdrant]   # 召回指标信息
    retrieved_values: list[ValueInfoEs]         # 召回字段取值信息
    table_infos: list[TableInfoState]           # 封装表信息
    metric_infos: list[MetricInfoState]         # 封装指标信息
    date_info: DateInfoState                    # 时间信息
    db_info: DBInfoState                        # 数据库环境信息
    org_scope: Optional[OrgScopeState]          # 业务范围 biz_scope（resolve_org 解析结果），非权限辖域
    time_range: Optional[TimeRangeState]        # 时间范围（resolve_time 解析结果，未识别为 None）
    scope_hint: str                             # 注入 generate_sql 的结构化文本，空串表示无
    as_of: Optional[str]                        # 时间基准 yyyyMMdd，未传为 None
    sql: str                                    # 生成的 SQL
    error: str | None                           # 校验错误信息（None 表示无错）
    blocked_reason: str | None                  # 写入意图拦截原因（None 表示未拦截）
    retry_count: int                            # 纠错重试计数（约束 L4）
    chat_history: list[dict]                    # 历史对话（多轮记忆，[{"query","sql"}]）
    identity: Optional[Identity]                # 当前请求身份（M1b-1），未鉴权为 None
    access_plan: NotRequired[Optional[AccessPlan]]  # 列级可见性单点判决（第 6 项 ③），
                                                # 由 resolve_scope 产出；None 表示「未经过 resolve_scope」
                                                # （与「判定为无权限」不同，后者是明确拒绝）。
                                                # NotRequired：只有 query_service._build_state 显式给值，
                                                # 测试/脚本里的最小 state 不必补。
    store_ids: Optional[list[str]]              # 权限辖域内的门店 ID（resolve_scope 结果，M1b-1；dw 里为 varchar）
    scope_paths: Optional[list[str]]            # 辖域原始 org_paths（resolve_scope 结果，M1b-1）
    last_injected_hash: Optional[str]           # 上一次注入结果的 sha1（inject_scope 幂等用，M1b-1）
    fatal_error: Optional[str]                  # 致命错误：鉴权/辖域/注入失败，不可重试、不可清除
    rejected_reason: Optional[str]              # 拒绝原因分类（审计用）：no_token / invalid_token /
                                                # scope_resolve_failed / inject_failed / scope_disjoint
    clarify: Optional[str]                      # 需要反问用户时的文案（非错误，M1b-2）
    dropped_metrics: Optional[list[str]]        # 因角色不可见而被剔除的指标名（M1b-2）
    analysis_intent: Optional[str]              # 分析意图：None | 'contribution'（M4 第 3 步）| 'anomaly'（M4 第 4 步）| 'outlier'（M4 第 5 步）
                                                # 'contribution' 时 sql 由 plan_analysis 的固定模板
                                                # 产出，不经 generate_sql、不调用 LLM
    result_warnings: NotRequired[Optional[list[dict]]]  # 结果层不变量的命中（result-invariants），
                                                # 元素是 {"code","message","evidence"}。
                                                # **只作附带信息，不阻断、不改 outcome**——
                                                # 命中的可能是「单组占比 100%」这种合法答案。
                                                # NotRequired：只有 execute_sql 显式给值，
                                                # 测试/脚本里的最小 state 不必补。
    degraded: NotRequired[Optional[str]]        # 降级原因码（llm-node-timeouts）。
                                                # 当前唯一取值 "filter_table_timeout"：
                                                # filter_table 的 LLM 调用超时，已降级为「不剪表」
                                                # （保留全部候选表继续执行），**不是失败**。
                                                # 读到它时：审计 outcome 保持不变、另附 degraded
                                                # 标记；评测把该轮计 DEGRADED（不算 PASS 也不算
                                                # FAIL）——「没验证成」与「错了」是两件事。
                                                # NotRequired：只有 filter_table 显式给值。


def format_chat_history(chat_history: list[dict]) -> str:
    """将历史对话序列化为文本，供注入 Prompt（升级二：多轮记忆）。"""
    if not chat_history:
        return "（无历史对话，这是本次会话的第一轮提问）"
    lines = []
    for i, item in enumerate(chat_history, 1):
        lines.append(f"{i}. 用户问题：{item.get('query', '')}")
        lines.append(f"   生成 SQL：{item.get('sql', '')}")
    return "\n".join(lines)
