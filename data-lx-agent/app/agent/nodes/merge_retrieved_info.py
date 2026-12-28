"""合并召回信息节点（merge_retrieved_info）

六步融合三路召回结果（字段 / 指标 / 取值）为结构化表/指标信息，
供后续过滤与 SQL 生成使用。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.access_plan import AccessPlan
from app.agent.scope_columns import column_allowed
from app.agent.state import (
    ColumnInfoState,
    DataAgentState,
    MetricInfoState,
    TableInfoState,
)
from app.core.log import logger
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant
from app.repositories.mysql.meta.models import ColumnInfoMySQL, TableInfoMySQL


# ============ 纯函数转换（约束 L5：无副作用） ============

def convert_column_info_from_mysql_to_qdrant(column_info: ColumnInfoMySQL) -> ColumnInfoQdrant:
    """ColumnInfoMySQL → ColumnInfoQdrant（字段向量 payload 结构）。"""
    return ColumnInfoQdrant(
        id=column_info.id,
        name=column_info.name,
        type=column_info.type,
        role=column_info.role,
        examples=column_info.examples or [],
        description=column_info.description,
        alias=column_info.alias or [],
        table_id=column_info.table_id,
    )


def convert_column_info_from_qdrant_to_state(column_info: ColumnInfoQdrant) -> ColumnInfoState:
    """ColumnInfoQdrant → ColumnInfoState（图状态中的字段结构）。"""
    return ColumnInfoState(
        name=column_info["name"],
        type=column_info["type"],
        role=column_info["role"],
        examples=column_info["examples"],
        description=column_info["description"],
        alias=column_info["alias"],
    )


def convert_metric_info_from_qdrant_to_state(metric_info: MetricInfoQdrant) -> MetricInfoState:
    """MetricInfoQdrant → MetricInfoState（图状态中的指标结构）。

    `formula` 用 `.get()` 读：它是后加的键，重建知识库之前写入的 payload
    没有它；而 formula 在 metric_info 表里本身可空，所以「无键」与「空值」
    都按「无结构化口径」处理，不写这个键（不写字面 None，见 MetricInfoState 注释）。
    """
    state = MetricInfoState(
        name=metric_info["name"],
        description=metric_info["description"],
        relevant_columns=metric_info["relevant_columns"],
        alias=metric_info["alias"],
    )
    formula = (metric_info.get("formula") or "").strip()
    if formula:
        state["formula"] = formula
    return state


async def merge_retrieved_info(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """合并三路召回结果。"""
    writer = runtime.stream_writer
    writer({"stage": "检索多路融合"})

    retrieved_columns: list[ColumnInfoQdrant] = state["retrieved_columns"]
    retrieved_values = state["retrieved_values"]
    retrieved_metrics: list[MetricInfoQdrant] = state["retrieved_metrics"]

    meta_mysql_repository = runtime.context["meta_mysql_repository"]

    # 字段 id → 字段向量对象，用于去重与补全
    retrieved_columns_map: dict[str, ColumnInfoQdrant] = {
        c["id"]: c for c in retrieved_columns
    }

    # 1. 指标 → 列：指标相关字段缺失时，查 meta 补入
    for retrieved_metric in retrieved_metrics:
        for relevant_column in retrieved_metric["relevant_columns"]:
            if relevant_column not in retrieved_columns_map:
                column_mysql = await meta_mysql_repository.get_column_info_by_id(relevant_column)
                if column_mysql is not None:
                    retrieved_columns_map[relevant_column] = convert_column_info_from_mysql_to_qdrant(column_mysql)

    # 2. 取值 → 列：取值对应字段缺失时补入，值并入 examples
    for retrieved_value in retrieved_values:
        column_id = retrieved_value["column_id"]
        column_value = retrieved_value["value"]
        if column_id not in retrieved_columns_map:
            column_mysql = await meta_mysql_repository.get_column_info_by_id(column_id)
            if column_mysql is not None:
                retrieved_columns_map[column_id] = convert_column_info_from_mysql_to_qdrant(column_mysql)
        if column_value not in retrieved_columns_map[column_id]["examples"]:
            retrieved_columns_map[column_id]["examples"].append(column_value)

    # 3. 列 → 表分组
    table_to_column_map: dict[str, list[ColumnInfoQdrant]] = {}
    for column in retrieved_columns_map.values():
        table_id = column["table_id"]
        table_to_column_map.setdefault(table_id, []).append(column)

    # 4. 补主外键字段（每表的主键/外键缺失时补入）
    for table_id in table_to_column_map:
        column_ids = [c["id"] for c in table_to_column_map[table_id]]
        key_columns = await meta_mysql_repository.get_key_column_by_table_id(table_id)
        for key_column in key_columns:
            if key_column.id not in column_ids:
                table_to_column_map[table_id].append(
                    convert_column_info_from_mysql_to_qdrant(key_column)
                )

    # 5. 转 TableInfoState 列表
    table_infos: list[TableInfoState] = []
    for table_id, columns in table_to_column_map.items():
        table: TableInfoMySQL = await meta_mysql_repository.get_table_info_by_id(table_id)
        table_infos.append(
            TableInfoState(
                name=table.name,
                role=table.role,
                description=table.description,
                columns=[convert_column_info_from_qdrant_to_state(c) for c in columns],
            )
        )

    # 6. 转 MetricInfoState 列表
    metric_infos = [convert_metric_info_from_qdrant_to_state(m) for m in retrieved_metrics]

    # 7. 末道过滤（M1b-2）：不可见列不得进入 add_extra_context → generate_sql 的 prompt
    #
    # 为什么必须在这里再做一次：本节点有两条「绕过 recall_column」的补列路径——
    #   ① 第 1 步根据 metric.relevant_columns 从 meta 补入列
    #   ② 第 4 步补入每表的主键/外键（column_info 里 role=primary_key/foreign_key）
    # 这两处补进来的列没经过召回层过滤。若此处不再拦，不可见列会直接进 prompt。
    allowed = (state.get("access_plan") or AccessPlan.from_identity(state.get("identity"))).allowed
    dropped_columns: list[str] = []
    for table_info in table_infos:
        kept_columns = []
        for column in table_info["columns"]:
            if column_allowed(column["name"], allowed):
                kept_columns.append(column)
            else:
                dropped_columns.append(column["name"])
        table_info["columns"] = kept_columns
    if dropped_columns:
        logger.info(
            "合并层按可见性剔除列：allowed={} dropped={}",
            sorted(allowed),
            sorted(set(dropped_columns)),
        )

    logger.info("合并召回信息：{} 张表，{} 个指标", len(table_infos), len(metric_infos))
    return {"table_infos": table_infos, "metric_infos": metric_infos}
