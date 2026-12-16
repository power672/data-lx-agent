"""SQL 校验节点（validate_sql）

用 EXPLAIN 预演 SQL，校验语法/对象/权限合法性（约束 L3）。
成功 error=None，失败 error=str(e)，不抛出异常（交由条件分支路由）。

静态守卫（AST）在执行 EXPLAIN 之前先跑，顺序：
单语句 → 只读 → 无笛卡尔积 → 补 LIMIT；任一失败即 error，不抛异常。

兜底：generate_sql 按 prompt 规则输出 REFUSE 时，直接转成写意图拦截
（blocked_reason=write_intent），不再进 correct_sql 重试。
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.fanout_guard import detect_fanout, detect_non_additive
from app.agent.nodes.guard_intent import REFUSE_MESSAGE
from app.agent.sql_guard import (
    GuardError,
    assert_no_cartesian,
    assert_no_dangerous_functions,
    assert_readonly,
    assert_single_statement,
    ensure_limit,
    parse_sql,
)
from app.agent.state import DataAgentState
from app.core.log import logger

LIMIT_CAP = 1000


async def validate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """校验 SQL 合法性。"""
    writer = runtime.stream_writer

    sql = state["sql"]

    # REFUSE 兜底：prompt 层拦下的写意图，转成与 guard_intent 一致的出口
    if sql.strip().upper() == "REFUSE":
        writer({"stage": "拒绝写入请求"})
        writer({"error": REFUSE_MESSAGE})
        logger.warning("generate_sql 返回 REFUSE，转为写意图拦截：query={}", state["query"])
        return {"blocked_reason": "write_intent"}

    writer({"stage": "校验SQL合法性"})

    dw_mysql_repository = runtime.context["dw_mysql_repository"]

    # 静态守卫：AST 结构校验 + 补 LIMIT（fail-closed）
    try:
        ast = parse_sql(sql)
        assert_single_statement(sql)
        assert_readonly(ast)
        assert_no_dangerous_functions(ast)
        assert_no_cartesian(ast)
        new_ast = ensure_limit(ast, LIMIT_CAP)
        new_sql = sql if new_ast is ast else new_ast.sql(dialect="mysql")
    except GuardError as e:
        logger.info("SQL 静态守卫拦截：{}，原因：{}", sql, str(e))
        return {"error": str(e)}

    if new_ast is not ast:
        writer({"stage": f"已追加 LIMIT {LIMIT_CAP}"})
        logger.info("明细查询补 LIMIT {}：{}", LIMIT_CAP, new_sql)

    # 扇出检测（grain-metadata）：JOIN 的连接键若不在右表唯一键内，
    # 结果会被放大。放在 EXPLAIN 之前——扇出是合法 SQL，
    # EXPLAIN 查不出来。
    #
    # 不可加度量检测（non-additive-guard）：行数没变多，但不可加的度量
    # （月目标/面积/快照库存）被 JOIN 后按左表行数重复累加。与扇出是两件事：
    # 扇出放大行数，这类放大的是「同一个值的份数」。
    # 两类警告合并返回——任一非空即拒绝，且都是可重试错误（correct_sql 能改写）。
    warnings = detect_fanout(new_sql) + detect_non_additive(new_sql)
    if warnings:
        logger.info("扇出/不可加度量拦截：{}", "；".join(warnings))
        # 返回 error 而非 fatal_error：两者都是**可重试**的错误——
        # correct_sql 能把它们改写成不扇出、不重复累加的形式。文案要可指导改写，
        # 因为这些 error 会进 correct_sql 的提示词。
        return {"error": "；".join(warnings)}

    try:
        await dw_mysql_repository.validate_sql(new_sql)
        logger.info("SQL 验证正确：{}", new_sql)
        return {"error": None, "sql": new_sql}
    except Exception as e:
        logger.info("SQL 验证失败：{}，错误：{}", new_sql, str(e))
        return {"error": str(e)}
