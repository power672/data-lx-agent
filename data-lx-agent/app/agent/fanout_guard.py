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
    """读取 conf/grain.yaml，返回 {表名: {"grain": ..., "unique": [...]}}。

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
        out[str(name).lower()] = {
            "grain": str((spec or {}).get("grain") or ""),
            "unique": [str(c).lower() for c in unique],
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
