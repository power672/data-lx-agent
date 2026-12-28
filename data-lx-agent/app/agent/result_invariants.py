"""结果层不变量：在「SQL 合法但算错」这一类上补两条结构检查。

## 为什么需要这一层

现有守卫全在 SQL 层：`assert_readonly` / `assert_no_cartesian` / 扇出检测 /
不可加度量检测 / EXPLAIN。它们拦的是「这条 SQL 会不会伤到数据或放大行数」。

而 C02 的失败形态是：`WHERE category_l1='膨化'` 写在外层、`SUM(...) OVER ()`
在里层——MySQL 先执行 `WHERE` 再算窗口函数，分母被截成单行，占比恒 `100.00`。
这条 SQL **完全合法**：EXPLAIN 通过、行数不放大、AST 无危险节点。
`validate_sql` 的 7 项检查没有一项能碰它。**只是答案错。**

这类错误在**结果层**有确定的签名——「占比恰好 100%」
「0 且有 COALESCE(SUM(」——这些不需要知道指标口径就能判，所以本模块
**不加类型系统、不要求先给 24 个指标分类**，只加两条零类型依赖的结构不变量。

## 设计约束（改动前先读）

1. **不抛异常、不阻断**。任何一条检查内部异常都吞掉并记日志——结果层检查
   是为了「多知道一点」，若它自己变成新的失败源，就本末倒置了。
2. **只标记不阻断**。两条都有已知误报场景（见各函数 docstring），
   所以文案统一写「疑似」，不写「错误」。
3. **不改 result 帧**。findings 走独立的 stage 提示与 state 字段，
   数据原样返回给用户——它可能只是「单组占比 100%」，是合法答案。

## 已删除的不变量：`check_all_null`（全 NULL）

曾尝试：「行数 > 0 且所有列值都是 None」→ `suspect_all_null`。
实测在真实 42 条 × 3 轮上命中 6 次，**全部误报**，根因：

　`SELECT SUM(x) FROM t WHERE <匹配 0 行>` 在 SQL 语义上**必然返回 1 行 NULL**。
　这是标准行为，不是异常；而 C06/C35 这类用例的 gold **正是期望 NULL/空**，
　不是 0。所以该不变量标记的是正确答案。

在 `GROUP BY` 场景下则基本不会命中（分组无数据 = 0 行，不是 1 行 NULL）。
**两种场景都无用，故删除。**

如果将来要抓「真的选错列导致全 NULL」，需要**先有指标类型信息**
（知道这一列本该非空），那是语义层（E4）之后的事，不能靠结构签名猜。
"""

import re
from dataclasses import dataclass, field

from app.core.log import logger

# 100.00 的判定容差。取 0.01 与评测的 exact 判据一致：
# 99.99 与 100.01 都算「贴着 100%」，都属于「分母可能被吞」的可疑区。
_PCT_TOLERANCE = 0.01

# 窗口函数里这些是「排名类」，不含分母语义。它们的 `OVER` 里没有求和分母，
# 所以不可能产生「分母被自身吞掉」的错误。
_RANKING_NAMES = frozenset({
    'ROW_NUMBER', 'RANK', 'DENSE_RANK', 'PERCENT_RANK', 'NTILE', 'CUME_DIST',
})

# 零兜底的两种典型写法。`SUM` 必须是括号内的第一个词，避免 `COALESCE(x, SUM(y))`
# 这种「兜的是别的列」被误判。
_ZERO_FALLBACK = re.compile(r'\b(COALESCE|IFNULL)\s*\(\s*SUM\s*\(', re.I)


@dataclass(frozen=True)
class Finding:
    """一条不变量命中。`code` 是机器可判的签名，`message` 给人看。"""

    code: str
    message: str
    evidence: dict = field(default_factory=dict)


def _to_float(v):
    """尽量转 float。转不了返回 None——**不抛异常**，因为结果里的值类型由驱动决定
    （Decimal / str / int / None 都见过），不该让类型差异变成新的失败源。"""
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _numeric_values(rows):
    """取出所有可转 float 的单元格（含列名，供 evidence 用）。"""
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        for col, v in row.items():
            f = _to_float(v)
            if f is not None:
                out.append((col, f, v))
    return out


def _has_window(sql: str) -> bool:
    """SQL 里是否有「带分母语义」的窗口函数。

    判法不是「有 `OVER(` 就算」——`ROW_NUMBER() OVER (ORDER BY ...)` 里
    根本没有分母，它产生不了「分母被自身吞掉」这种错。

    也不能用「先把排名函数名删掉再看还有没有 OVER(」：删掉的只是名字，
    `OVER (` 还在，判据形同虚设（这个写法本身是错的，已被本用例抓出来）。
    正确做法是**对每个 `OVER(` 往回找它所属的函数名**，只要有一个不是
    排名类，就算有分母语义。
    """
    if not re.search(r'\bOVER\s*\(', sql, re.I):
        return False
    for m in re.finditer(r'\bOVER\s*\(', sql, re.I):
        head = sql[:m.start()].rstrip()
        if not head.endswith(')'):
            # `SUM(x) OVER (` 与 `SUM(x)FILTER(...) OVER (` 之外，
            # 形如 `... OVER (` 前面不是右括号时无法确定函数名，从严算作有分母。
            return True
        fn = _func_name_before(head[:-1])
        if fn is None or fn not in _RANKING_NAMES:
            return True
    return False


def _func_name_before(head: str) -> str | None:
    """`head` 以某个 `)` 结尾（已被调用方去掉），取出该右括号对应的函数名。

    从尾部向前做括号配对，配对到的开括号前紧邻的标识符就是函数名。
    `SUM(SUM(amount))` 这类嵌套返回最内层的函数名。
    """
    depth = 1
    for i in range(len(head) - 1, -1, -1):
        ch = head[i]
        if ch == ')':
            depth += 1
        elif ch == '(':
            depth -= 1
            if depth == 0:
                m = re.search(r'(\w+)\s*$', head[:i])
                return m.group(1).upper() if m else None
    return None


def check_self_denominator(sql, rows) -> list[Finding]:
    """I1：占比恰好 100%，且 SQL 是「分组 + 窗口函数」，结果却只有 1 行。

    含义：分组后被外层 `WHERE` 过滤到只剩 1 行，窗口函数的分母 = 自身。

    ⚠️ **已知误报**：「某维度只有 1 个分组时占比 100% 是合法的」。
    例如库里确实只有「膨化」一个品类时，占比 100% 就是正确答案。
    所以本函数只标记、不阻断，文案写「疑似」。
    """
    if not rows or len(rows) != 1:
        return []
    if not _has_window(sql) or not re.search(r'\bGROUP\s+BY\b', sql, re.I):
        return []

    hits = [(col, f) for col, f, _ in _numeric_values(rows)
            if abs(f - 100.0) <= _PCT_TOLERANCE]
    if not hits:
        return []

    cols = '、'.join(col for col, _ in hits)
    return [Finding(
        code='suspect_self_denominator',
        message=(f'结果校验：{cols} 为 100.00% 但分组只有一行，'
                 f'疑似分母被自身吞掉（WHERE 早于窗口函数执行）'),
        evidence={'columns': [c for c, _ in hits], 'row_count': len(rows)},
    )]


def check_zero_fallback(sql, rows) -> list[Finding]:
    """I3：结果里有 0，且 SQL 用 `COALESCE(SUM(` / `IFNULL(SUM(` 兜底。

    含义：把「无数据」兜成「0 元」——用户看到 0 会以为「卖了 0 元」，这是撒谎。
    C06（火星一号店）实测五轮挂一轮，就是模型写了 `COALESCE(SUM(gmv), 0)`。

    ⚠️ 已知误报：真·零销售（那天确实一单没卖）也是 0。区分不了，
    所以只标记；要根治得让 SQL 区分「无数据」与「零值」，那是口径问题。
    """
    if not rows or not _ZERO_FALLBACK.search(sql):
        return []

    zeros = [(col, v) for col, f, v in _numeric_values(rows) if f == 0.0]
    if not zeros:
        return []

    cols = '、'.join(col for col, _ in zeros)
    return [Finding(
        code='suspect_zero_fallback',
        message=(f'结果校验：{cols} 为 0 且 SQL 用了 COALESCE/IFNULL(SUM(...))，'
                 f'疑似把「无数据」兜成「0」'),
        evidence={'columns': [c for c, _ in zeros]},
    )]


def check_result_invariants(sql, rows) -> list[Finding]:
    """汇总入口。两条全部跑一遍，任一条内部异常都吞掉。

    **绝不抛异常**：结果层检查若自己变成新的失败源，比不检查更糟。

    `check_all_null`（全 NULL）已删除，原因见模块 docstring 末节：
    它标记的是裸聚合在空集上的**正确答案**。
    """
    findings: list[Finding] = []
    for fn, args in (
        (check_self_denominator, (sql, rows)),
        (check_zero_fallback, (sql, rows)),
    ):
        try:
            findings.extend(fn(*args))
        except Exception as e:  # noqa: BLE001
            logger.warning('结果不变量 {} 执行异常（已忽略）：{}', fn.__name__, e)
    return findings
