"""JOIN 扇出检测（grain guard）。

扇出（fan-out）指：按非唯一键 JOIN 右表时，左表每一行会匹配到右表多行，
使结果行数放大、聚合值同比例放大。这类 SQL 语法完全合法，
AST 守卫（只读/单语句/笛卡尔积）、EXPLAIN、辖域注入都拦不住它。

实例：C13「今年销售额」生成 `JOIN dim_date ON month_key`，
dim_date 是日粒度、month_key 只是属性，结果放大 18.53 倍。

判定依据是「人声明的粒度」，来自 conf/grain.yaml（不是 meta.column_info——
后者每次重建知识库都会被 truncate 清空）。

调用方：本模块只返回警告清单，不改写 SQL、不执行 SQL、不抛异常。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

DIALECT = "mysql"

# app/agent/fanout_guard.py -> data-lx-agent/
_ROOT = Path(__file__).resolve().parents[2]
GRAIN_PATH = _ROOT / "conf" / "grain.yaml"


@lru_cache(maxsize=1)
def load_grain() -> dict[str, dict]:
    """读取 conf/grain.yaml，返回 {表名: {"grain": ..., "unique": [...], "non_additive": [...]}}。

    模块级缓存（lru_cache）：每条 SQL 都读一次文件没必要，
    而 grain.yaml 在进程生命周期内不会变。测试要换内容时调
    `load_grain.cache_clear()`。
    """
    with GRAIN_PATH.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    tables = raw.get("tables") or {}
    out: dict[str, dict] = {}
    for name, spec in tables.items():
        unique = (spec or {}).get("unique") or []
        if not isinstance(unique, list):
            unique = [unique]
        non_additive = (spec or {}).get("non_additive") or []
        if not isinstance(non_additive, list):
            non_additive = [non_additive]
        out[str(name).lower()] = {
            "grain": str((spec or {}).get("grain") or ""),
            "unique": [str(c).lower() for c in unique],
            "non_additive": [str(c).lower() for c in non_additive],
        }
    return out


def _alias_map(ast: exp.Expression) -> dict[str, str]:
    """建立 别名/表名 -> 表名 的映射，用于把 ON 里的 `a.month_key` 归到表。"""
    mapping: dict[str, str] = {}
    for table in ast.find_all(exp.Table):
        name = table.name.lower()
        if not name:
            continue
        mapping[name] = name
        alias = table.alias
        if alias:
            mapping[alias.lower()] = name
    return mapping


def _right_table_name(join: exp.Join) -> str | None:
    """取 JOIN 右表的表名；右表是子查询/函数等非 Table 时返回 None。"""
    node = join.this
    if isinstance(node, exp.Table):
        name = node.name
        return name.lower() if name else None
    return None


def _right_keys(join: exp.Join) -> set[str]:
    """取 ON 条件里属于右表的列名集合。

    `ON a.month_key = d.month_key` 中 d 若是右表别名，则 `month_key` 属于右表。
    只认**明确带右表限定**的列——不带限定的列无法判断归属，不计入
    （这类写法在真实 SQL 里很少，且此时通常也无从判定，见 detect_fanout 的兜底）。
    """
    node = join.this
    if not isinstance(node, exp.Table):
        return set()

    right_names = {node.name.lower()} if node.name else set()
    if node.alias:
        right_names.add(node.alias.lower())

    keys: set[str] = set()

    # USING (col, ...)
    using = join.args.get("using")
    if using:
        for col in using:
            keys.add(col.name.lower())

    on = join.args.get("on")
    if on is not None:
        for column in on.find_all(exp.Column):
            qualifier = (column.table or "").lower()
            if qualifier and qualifier in right_names:
                keys.add(column.name.lower())

    return keys


def detect_non_additive(sql: str) -> list[str]:
    """返回「不可加度量被跨粒度 SUM」的警告清单；空列表表示无问题。

    与 detect_fanout 分开是刻意的：
      - detect_fanout 判「行数是否变多」（结构性）
      - detect_non_additive 判「不可加的度量是否被累加」（语义性）
    两类错的成因不同、改写方式不同、文案也不同，混在一个函数里
    会让任一方的文案改动波及另一方。

    解析失败返回一条「无法解析」的警告（与 detect_fanout 一致，不抛异常）。
    注意：调用方传入的通常是已通过 parse_sql 校验的 SQL，
    解析失败在此几乎不会发生，但保持与 fanout 同样的降级策略。
    """
    try:
        ast = sqlglot.parse_one(sql, dialect=DIALECT)
    except Exception as exc:  # noqa: BLE001
        return [f"无法解析 SQL，不可加度量检测未执行：{type(exc).__name__}"]

    if ast is None:
        return ["无法解析 SQL，不可加度量检测未执行：解析结果为空"]

    return _detect_non_additive_sum(ast)


def detect_fanout(sql: str) -> list[str]:
    """返回扇出警告清单；空列表表示无问题。

    判定（对每个 JOIN）：
      右表 = join.this（必须是 Table）
      连接键 = ON 条件中属于右表（或其别名）的列
      右表在 grain.yaml 的 unique 里 → 连接键 ⊄ unique 即警告
      右表未声明 → 警告（未知不等于安全）
    解析失败 → 返回一条「无法解析」的警告（不抛异常）
    """
    try:
        ast = sqlglot.parse_one(sql, dialect=DIALECT)
    except Exception as exc:  # noqa: BLE001 - 任何解析失败都降级为警告
        return [f"无法解析 SQL，扇出检测未执行：{type(exc).__name__}"]

    if ast is None:
        return ["无法解析 SQL，扇出检测未执行：解析结果为空"]

    grain = load_grain()
    aliases = _alias_map(ast)
    warnings: list[str] = []

    joins = list(ast.find_all(exp.Join))
    if not joins:
        return []

    # 左表：FROM 里的第一个表，用于在文案里给出两表 grain 对比。
    left_table = None
    for table in ast.find_all(exp.Table):
        left_table = table.name.lower() if table.name else None
        break

    for join in joins:
        right = _right_table_name(join)
        if right is None:
            # 右表是子查询/表达式，粒度无从声明——按「未知不等于安全」处理，
            # 但这类 JOIN 在生成链路里几乎没有，文案里说明即可。
            warnings.append(
                "JOIN 右表不是基表（子查询或表达式），无法校验粒度——"
                "请改写成对基表的 JOIN 以便校验扇出"
            )
            continue

        keys = _right_keys(join)
        key_text = "、".join(sorted(keys)) if keys else "（未识别）"

        if right not in grain:
            warnings.append(
                f"扇出风险：右表 {right} 未在 conf/grain.yaml 声明唯一键，"
                f"连接键 {key_text} 无法校验——未声明的表不能假定唯一"
            )
            continue

        declared_unique = grain[right]["unique"]
        right_grain = grain[right]["grain"] or "（未描述）"

        if not keys:
            warnings.append(
                f"扇出风险：JOIN {right}（粒度 {right_grain}）的连接键无法从 ON 条件识别，"
                f"其唯一键为 {_fmt_unique(declared_unique)}——请显式写出连接列"
            )
            continue

        # 判定：连接键必须覆盖全部唯一键成员才不扇出。
        missing = [c for c in declared_unique if c not in keys]
        if missing:
            left_grain = (
                grain[left_table]["grain"]
                if left_table and left_table in grain
                else (left_table or "左表")
            )
            warnings.append(
                f"扇出风险：JOIN {right} ON {'、'.join(sorted(keys))} 会放大结果——"
                f"{'、'.join(sorted(keys))} 不是 {right} 的唯一键"
                f"（唯一键是 {_fmt_unique(declared_unique)}，粒度为 {right_grain}）。"
                f"左表粒度 {left_grain} × 右表粒度 {right_grain}，"
                f"每条左行会匹配多条右行。"
                f"请改为按 {_fmt_unique(declared_unique)} 关联，"
                f"或直接用连接键做过滤条件而不 JOIN。"
            )

    return warnings


def _fmt_unique(unique: list[str]) -> str:
    return "(" + ", ".join(unique) + ")" if len(unique) > 1 else (unique[0] if unique else "（空）")


# ============ 不可加度量检测（non-additive guard） ============


def _summed_column(node: exp.Sum) -> exp.Column | None:
    """取出 SUM(...) 里被求和的列；取不出（表达式/字面量/多层）返回 None。

    只处理最常见的三种形态：
      SUM(col)            → Column
      SUM(t.col)          → Column
      SUM(col * 2)        → 取表达式里唯一的那个 Column（缩放写法）
    嵌套聚合（SUM(AVG(x))）本身非法，不处理。
    """
    inner = node.this
    if inner is None:
        return None
    if isinstance(inner, exp.Column):
        return inner

    # SUM(a * b) / SUM(a + b) 这类：取其中唯一的列
    if isinstance(inner, (exp.Mul, exp.Div, exp.Add, exp.Sub)):
        columns = list(inner.find_all(exp.Column))
        # 去重后恰好一个列名才算「被求和的列」；多列说明是复合表达式，
        # 归属不明，跳过（宁可漏报也不误报）。
        if columns and len({c.name.lower() for c in columns}) == 1:
            return columns[0]
        return None
    return None


def _nearest_select(node: exp.Expression) -> exp.Select | None:
    """向上找最近的 SELECT 祖先。"""
    parent = node.parent
    while parent is not None:
        if isinstance(parent, exp.Select):
            return parent
        parent = parent.parent
    return None


def _base_table(select: exp.Select) -> str | None:
    """取 SELECT 的 FROM 基表名（from_.this）；非表（子查询等）返回 None。

    注意 sqlglot 30.x 的键名是 `from_`（带下划线），不是 `from`。
    """
    from_ = select.args.get("from_")
    if from_ is None:
        return None
    node = from_.this
    if isinstance(node, exp.Table):
        name = node.name
        return name.lower() if name else None
    return None


def _detect_non_additive_sum(ast: exp.Expression) -> list[str]:
    """SUM(非主表的 non_additive 列) → 警告。

    「主表」= 该 SUM 所在的 SELECT 的 FROM 表。
    子查询里的 SUM 以自己的 SELECT 的 FROM 为准。

    为什么用「非主表」而不是「比较两侧粒度」：
      SELECT SUM(target_gmv) FROM fact_target          → 主表，放行
      SELECT SUM(t.target_gmv) FROM 细表 JOIN fact_target t → 警告
    「是否来自 JOIN 表」用 AST 一眼能看出；「谁粒度更细」要读表结构、
    解析 join 链，复杂且易错。
    """
    grain = load_grain()
    aliases = _alias_map(ast)
    warnings: list[str] = []

    for sum_node in ast.find_all(exp.Sum):
        column = _summed_column(sum_node)
        if column is None:
            continue

        select = _nearest_select(sum_node)
        if select is None:
            continue
        base = _base_table(select)

        # 列所属的表：优先用限定名，没有限定名时无法判断归属 → 跳过
        qualifier = (column.table or "").lower()
        if not qualifier:
            continue
        table = aliases.get(qualifier, qualifier)

        # 列来自基表 → 无歧义，放行
        if base is not None and table == base:
            continue

        spec = grain.get(table)
        if spec is None:
            continue
        column_name = column.name.lower()
        if column_name not in spec["non_additive"]:
            continue

        base_text = base or "（子查询/无法识别）"
        base_grain = grain.get(base or "", {}).get("grain") or base_text
        table_grain = spec["grain"] or table
        # 文案只描述问题，不给具体 SQL 改写——理由（C26 实测）：
        # 守卫把「改为子查询先聚合」写死成建议，模型照做后坪效从
        # 107.69（元/㎡/天）变成 2369.24（元/㎡/月），把对的答案改错。
        # AST 看不到指标口径，无法判断这个 N 倍放大是口径需要还是缺陷，
        # 因而不具备给出改写的资格。
        warnings.append(
            f"{table}.{column_name} 是不可加度量（{table_grain}），"
            f"却在一个以 {base_text}（{base_grain}）为主表的查询里被 SUM——"
            f"JOIN 后它会被按左表行数重复累加，结果偏大 N 倍（N = 左表每个"
            f"{table_grain}对应的行数）。"
            f"请确认这个求和是否需要跨粒度；若不需要，改为子查询先聚合。"
        )

    return warnings
