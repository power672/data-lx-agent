"""SQL 静态守卫：AST 结构校验（fail-closed）。

判定依据是语法树，不是前缀匹配：
- 无法解析 → 拒绝（不降级放行）
- 多语句 → 拒绝
- 全树含 DML/DDL → 拒绝
- 顶层必须是只读查询（Select / Union / 括号包裹的 Select）

调用方：本模块只抛 GuardError，不改写 SQL、不执行 SQL。
"""

from sqlglot import exp, parse

DIALECT = "mysql"

# 全树任一节点命中即拒绝
_FORBIDDEN = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Grant,
    exp.TruncateTable,
    exp.Merge,
    exp.Command,
)

# 允许的顶层节点：Union 是 (SELECT ...) UNION (SELECT ...) 的形态
_READONLY_TOP = (exp.Select, exp.Union, exp.Subquery)

# 禁用函数（大写）。两类：拖垮服务（SLEEP/BENCHMARK/锁等待）、
# 读服务器文件或执行系统命令（LOAD_FILE/SYS_EXEC 等）。
# 注意 sqlglot 解析分两类：内置函数得专用节点（sql_name()），
# 其余走 exp.Anonymous（函数名在 .this 字符串里），故取名字要两条路都走。
_DANGEROUS_FUNCS = frozenset(
    {
        "SLEEP",
        "BENCHMARK",
        "LOAD_FILE",
        "GET_LOCK",
        "RELEASE_LOCK",
        "MASTER_POS_WAIT",
        "SYS_EXEC",
        "SYS_EVAL",
        "UPDATEXML",
        "EXTRACTVALUE",
    }
)


def _func_name(node: exp.Expression) -> str:
    """取函数名并统一大写。

    exp.Anonymous 的名字是字符串（node.this），内置函数节点用 sql_name()。
    """
    if isinstance(node, exp.Anonymous):
        raw = node.this
        return raw.upper() if isinstance(raw, str) else ""
    try:
        return (node.sql_name() or "").upper()
    except Exception:  # noqa: BLE001 - 取不到名字视为不命中，不影响其他规则
        return ""


class GuardError(Exception):
    """静态守卫拒绝执行，message 为可读中文原因。"""


def parse_sql(sql: str) -> exp.Expression:
    """以 mysql 方言解析为单条 AST；失败或为空抛 GuardError。"""
    if not sql or not sql.strip():
        raise GuardError("无法解析 SQL：输入为空")
    try:
        statements = parse(sql, dialect=DIALECT)
    except Exception as exc:  # noqa: BLE001 - 任何解析异常都视为不可判定
        raise GuardError(f"无法解析 SQL：{type(exc).__name__}: {exc}") from exc

    ast = statements[0] if statements else None
    if ast is None:
        raise GuardError("无法解析 SQL：解析结果为空")
    return ast


def assert_single_statement(sql: str) -> None:
    """语句数 > 1 即拒绝（栈式注入的典型形态）。"""
    if not sql or not sql.strip():
        raise GuardError("无法解析 SQL：输入为空")
    try:
        statements = parse(sql, dialect=DIALECT)
    except Exception as exc:  # noqa: BLE001
        raise GuardError(f"无法解析 SQL：{type(exc).__name__}: {exc}") from exc

    statements = [s for s in statements if s is not None]
    if len(statements) > 1:
        raise GuardError(f"检测到 {len(statements)} 条语句，只允许单条只读查询")


def assert_readonly(ast: exp.Expression) -> None:
    """全树无 DML/DDL，且顶层为只读查询；否则抛 GuardError。"""
    if ast is None:
        raise GuardError("无法解析 SQL：语法树为空")

    for node in ast.walk():
        if isinstance(node, _FORBIDDEN):
            raise GuardError(f"检测到写操作 {type(node).__name__}，只允许只读查询")

    if not isinstance(ast, _READONLY_TOP):
        raise GuardError(f"顶层语句为 {type(ast).__name__}，只允许 SELECT")

    if isinstance(ast, exp.Subquery):
        inner = ast.this
        if not isinstance(inner, (exp.Select, exp.Union)):
            raise GuardError(f"括号内为 {type(inner).__name__}，只允许 SELECT")


def assert_no_dangerous_functions(ast: exp.Expression) -> None:
    """全树不得出现禁用函数；命中即抛 GuardError。

    覆盖两类：拖垮服务（SLEEP/BENCHMARK/锁等待）、
    读写服务器资源（LOAD_FILE/SYS_EXEC/UPDATEXML 等）。
    """
    if ast is None:
        raise GuardError("无法解析 SQL：语法树为空")

    for node in ast.walk():
        if not isinstance(node, exp.Func):
            continue
        name = _func_name(node)
        if name in _DANGEROUS_FUNCS:
            raise GuardError(f"检测到禁用函数 {name}，拒绝执行")


def assert_no_cartesian(ast: exp.Expression) -> None:
    """拦截笛卡尔积：JOIN 必须带 ON/USING，FROM 不得逗号隐式连接。

    注意：sqlglot（mysql 方言）会把无 ON 的 `JOIN b` 归一化为 `CROSS JOIN`，
    与显式 CROSS JOIN 在 AST 上无法区分；`FROM a, b` 则解析为 kind=None 的 Join。
    因此这里对「无 ON 且无 USING」一律拒绝，显式 CROSS JOIN 也一并拒绝——
    明细表上的 CROSS JOIN 同样是笛卡尔积，fail-closed 不放过。
    """
    if ast is None:
        raise GuardError("无法解析 SQL：语法树为空")

    for join in ast.find_all(exp.Join):
        has_on = join.args.get("on") is not None
        has_using = join.args.get("using") is not None
        if not has_on and not has_using:
            kind = join.args.get("kind") or ""
            target = join.this.sql(dialect=DIALECT) if join.this is not None else "?"
            if kind.upper() == "CROSS":
                raise GuardError(
                    f"检测到笛卡尔积连接（{target} 缺 ON 条件或被解析为 CROSS JOIN），拒绝执行"
                )
            raise GuardError(f"检测到笛卡尔积连接（{target} 缺 ON 条件），拒绝执行")

    # FROM 中出现逗号分隔的多表：sqlglot 归到 joins 且 kind=None，上面的循环已覆盖；
    # 这里再兜一层，防上层表达式（如 Union 分支）漏检。
    for select in ast.find_all(exp.Select):
        if select.args.get("from_") is None:
            continue
        joins = select.args.get("joins") or []
        for join in joins:
            if join.args.get("on") is None and join.args.get("using") is None:
                raise GuardError("FROM 中出现逗号分隔的隐式连接，拒绝执行")


def ensure_limit(ast: exp.Expression, cap: int = 1000) -> exp.Expression:
    """明细查询无 LIMIT 时追加 cap；纯聚合（无 GROUP BY 且投影无聚合函数）原样返回。

    返回新 AST（不就地修改入参）。非 Select 顶层（如 Union）不做处理——
    本变更只覆盖明细查询，UNION 的裁剪留待后续变更。
    """
    if not isinstance(ast, exp.Select):
        return ast

    if ast.args.get("limit") is not None:
        return ast

    if ast.args.get("group") is not None:
        return ast.limit(cap)

    has_agg = any(
        isinstance(node, exp.AggFunc) for expr in ast.expressions for node in expr.walk()
    )
    if has_agg:
        return ast

    return ast.limit(cap)
