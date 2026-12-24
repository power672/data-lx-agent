"""列级可见性（M1b-2）

判据是**属性求交**，不是角色映射：

    列敏感级别 ∈ 身份允许的敏感级别集合

- 「列 → 敏感级别」是列的事实，与角色无关（P2 会迁进 meta.column_info.sensitivity，
  本批先用代码常量，因为加列 + 重建元数据属独立变更）。
- 「身份 → 允许的敏感级别集合」来自 JWT claim `cols`（Identity.visible_cols）。
- 未登记的列一律视为 `public`；身份集合为空 → 除 public 外全部不可见。

为什么删掉「角色 → 是否可见」的白名单映射：那等于用角色推导列可见性，
与基线「角色与可见列是两个维度，不可互相推导」冲突，且每加一个角色都要改代码。

敏感列清单来自实查（2026-12-14，information_schema.columns where table_schema='dw'
且 column_name 含 cost/profit/margin）：只有 `dws_store_day.cost` 与
`dim_product.cost_price` 两个。

裁剪是「删键」而非「置 NULL」：置 NULL 表示「字段存在但值缺失」，
与「无权查看」语义不同，前端无法区分。

为何按 SQL 血缘而非结果列名判定：`SELECT SUM(cost) AS total_cost` 的输出列名是
`total_cost`，按名字匹配会整条放行（实测 area 曾因此拿到成本合计）。
"""

from typing import Iterable, Optional

import sqlglot
from sqlglot import exp

from app.core.log import logger

PUBLIC = "public"

# 列 → 敏感级别。这是「列的事实」，与角色无关。
COLUMN_SENSITIVITY = {
    "cost": "cost",
    "cost_price": "cost",
}

DIALECT = "mysql"


def column_sensitivity(name: str) -> str:
    """从 table.column 或裸列名求敏感级别；未登记 → public。"""
    if not name:
        return PUBLIC
    return COLUMN_SENSITIVITY.get(str(name).split(".")[-1].lower(), PUBLIC)


def column_allowed(column: str, allowed: Iterable[str]) -> bool:
    """列是否对当前身份可见。

    判据：**public 恒放行；其余按「敏感级别 ∈ 身份允许集合」求交。**

    public 为什么排在求交之前（2026-12-24，修例 1）：
    原实现是一行 `column_sensitivity(name) in allowed`，于是 `allowed=set()` 时
    连 public 列都判不可见。但本模块 docstring 写的是「身份集合为空 →
    **除 public 外**全部不可见」，`auth.py` 的注释也在担心「空集合会让所有列
    都不可见（含 public），语义错乱」——**现状与这两处描述都相反**。

    同一件事「没有额外授权」，指标侧（`filter_metric.visible_to_role`）理解为
    「放行」，列侧理解为「全拒绝」，两个默认方向相反。改完后两边一致：
    - `allowed=["public"]`（auth 的缺省）→ 只能看 public
    - `allowed=[]`（异常输入）→ 也只能看 public
    两种状态不再有两种解释。

    ⚠️ 非空集合下行为**完全不变**：`allowed={"public"}` 时 cost 仍被拒
    （C18 依赖这条），`allowed={"*"}` 时 cost 仍被拒（通配已移除，不等同放行）。

    参数类型放宽到 Iterable：调用方有的传 set、有的传 list、有的传 None，
    统一在这里 `set(allowed or ())` 收口，避免每处都写 `or []`（原先 5 处各写一遍）。
    """
    level = column_sensitivity(column)  # 未登记 → PUBLIC
    if level == PUBLIC:
        return True
    return level in set(allowed or ())


def _denied_output_name(select_exp, allowed: set[str]) -> Optional[str]:
    """单个投影表达式若引用了不可见列，返回其输出名（别名优先）。"""
    hit = any(
        not column_allowed(col.name, allowed)
        for col in select_exp.find_all(exp.Column)
    )
    if not hit:
        return None
    if select_exp.alias:
        return select_exp.alias
    # 裸列投影：`proj` 本身就是 Column，名字直接取 name。
    # 注意不能用 `select_exp.this`——对 Column 来说 this 是 Identifier，
    # 不是 Column，isinstance 判 false 会返回 None（这里曾漏裁 `SELECT cost`）。
    if isinstance(select_exp, exp.Column):
        return select_exp.name
    inner = select_exp.this
    if isinstance(inner, exp.Column):
        return inner.name
    # 表达式无别名（如 `SUM(cost)`）：退回用表达式自己的输出名，
    # 与 MySQL 结果集列名一致，这样 trim_by_output_columns 才能对上键。
    return select_exp.sql(dialect=DIALECT)


def referenced_source_columns(sql: str) -> list[str]:
    """收集 SQL 里引用到的**所有**源列名（去库/表前缀，保留列名）。

    必须覆盖所有位置：WHERE / GROUP BY / HAVING / ORDER BY / JOIN ON /
    子查询 / CTE —— 不只是 SELECT 投影。`WHERE cost > 100` 同样是在用不可见字段，
    只查投影会漏掉这一类。

    实现上直接遍历整棵 AST 的所有 `exp.Column` 节点（`find_all` 是递归的，
    天然包含上述全部位置与子查询），不手工枚举子句类型——枚举一定会漏。

    解析失败返回空列表：解析失败不在这里报错，交给上游 AST 守卫
    （execute_sql 的 assert_readonly / assert_single_statement 已经拦过一轮）。
    """
    try:
        ast = sqlglot.parse_one(sql, dialect=DIALECT)
    except Exception as e:  # noqa: BLE001 —— 解析失败不在此处报错
        logger.warning("引用列血缘解析失败，返回空列表：{}", e)
        return []

    names: set[str] = set()
    for column in ast.find_all(exp.Column):
        # column.name 已去掉库/表前缀（db.table.col → col）
        if column.name:
            names.add(column.name)
    return sorted(names)


def denied_output_columns(
    sql: str, rows: list[dict], allowed: set[str]
) -> list[str]:
    """按 SQL 血缘找出「输出里引用了不可见列」的结果列名。

    规则：
    - 投影不含 `*` → **只走血缘**，不按结果名匹配（避免别名绕过）
    - 投影含 `*` → 静态不可知，退回用结果行里真实出现的键名做属性判定
    """
    try:
        ast = sqlglot.parse_one(sql, dialect=DIALECT)
    except Exception as e:  # noqa: BLE001 —— 解析失败不阻断查询
        logger.warning("列级可见性 AST 解析失败，退回结果列名判定：{}", e)
        if rows:
            return sorted({k for k in rows[0] if not column_allowed(k, allowed)})
        return []

    denied: list[str] = []
    has_star = False

    for select_exp in ast.find_all(exp.Select):
        for proj in select_exp.expressions:
            if isinstance(proj, exp.Star) or (
                isinstance(proj, exp.Column) and proj.is_star
            ):
                has_star = True
                continue
            name = _denied_output_name(proj, allowed)
            if name:
                denied.append(name)

    # 兜底只在投影含 `*` 时启用：此时静态列不可知，只能看结果里真有哪些键
    if has_star and rows:
        denied.extend(k for k in rows[0] if not column_allowed(k, allowed))

    return sorted(set(denied))


def trim_by_output_columns(
    rows: list[dict], output_columns: Iterable[str]
) -> tuple[list[dict], list[str]]:
    """按输出列名删键，只删结果里真实存在的（返回实际被裁列名排序列表）。"""
    if not rows or not output_columns:
        return rows, []
    actual = sorted({c for c in output_columns if c in rows[0]})
    if not actual:
        return rows, []
    drop = set(actual)
    return [{k: v for k, v in row.items() if k not in drop} for row in rows], actual


def drop_invisible_columns(
    rows: list[dict], allowed: set[str]
) -> tuple[list[dict], list[str]]:
    """按结果键名直接删掉不可见列（用于 SELECT * 兜底）。"""
    if not rows:
        return rows, []
    denied = sorted({k for k in rows[0] if not column_allowed(k, allowed)})
    return trim_by_output_columns(rows, denied)
