"""可切维度声明加载与构建期校验（dimension map）。

把「某指标能按哪些维度切」变成一份**可校验的声明**，来自 conf/dimension.yaml。
与 conf/grain.yaml 同一模式：独立配置文件 + 独立加载器 + 模块级缓存。

为什么不是从库里推断（2026-12-19 实查，三条路都堵死）：
  1. dw 库真外键约束 **0 条**（information_schema.KEY_COLUMN_USAGE 实查）。
     22 行复合主键存在，但主键 ≠ 外键，没有「事实→维」的可查询路径。
  2. 按命名约定推断有假阳性：实跑推出 22 条关联，其中
     snapshot_inventory.status → dim_store.status（库存状态被当成门店状态）、
     dws_store_cate_day.category_l1 → dim_product.category_l1（碰巧同名）都是错的。
  3. meta.metric_info **没有任何维度字段**。它的 relevant_columns 列的是
     **度量列**（GMV 只对应 fact_order.order_amount 一列），不是维度。
     meta.column_info.role 是唯一隐含维度信号的字段（dimension 34 条），
     但它只说「这列是维度」，不说归属哪张维表、哪一层、哪个指标可用。

所以声明只能人写，机器只能**校验它没写错**——这正是本模块的第二个职责。

调用方：
  - 运行期：`dimensions_for(metric)` 给 add_extra_context 拼【可切维度】段
  - 构建期：`validate_dimensions(repository)` 逐条核对物理引用，查不到即 raise
"""

from __future__ import annotations

import difflib
import re
from functools import lru_cache
from pathlib import Path

import yaml

from app.core.log import logger

# app/agent/dimension_map.py -> data-lx-agent/
_ROOT = Path(__file__).resolve().parents[2]
DIMENSION_PATH = _ROOT / "conf" / "dimension.yaml"


class DimensionDeclarationError(ValueError):
    """维度声明与物理库不符。

    刻意用异常而非警告：声明写错的后果是模型按一个不存在的列生成 SQL，
    而 validate_sql 的静态守卫**不查列名**（AST 只看语法/只读/笛卡尔积），
    扇出检测也不看列存在性，只有最后的 EXPLAIN 才会抛 Unknown column，
    再转成可重试 error 走 correct_sql —— 那时已经浪费了三轮重试。
    构建期炸掉，比运行期每问一次错一次便宜得多。
    """


@lru_cache(maxsize=1)
def load_dimensions() -> dict:
    """读取 conf/dimension.yaml，返回规范化后的声明。

    返回结构：
        {
          "dimensions": [ {name, dim_table, dim_key, value_column, label_column,
                           dim_filter, fact_key, redundant, bridge, note}, ... ],
          "metric_overrides": {指标名: [维度名, ...]},
        }

    模块级缓存（lru_cache）：声明在进程生命周期内不会变，每条 SQL 都读文件没必要。
    测试要换内容时调 `load_dimensions.cache_clear()`。
    """
    with DIMENSION_PATH.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    dims: list[dict] = []
    for spec in raw.get("dimensions") or []:
        spec = spec or {}
        name = str(spec.get("name") or "").strip()
        if not name:
            raise DimensionDeclarationError("conf/dimension.yaml 有一条维度缺 name")

        fact_key = spec.get("fact_key") or {}
        if not isinstance(fact_key, dict):
            raise DimensionDeclarationError(
                f"维度「{name}」的 fact_key 必须是 表名→列名 的映射，实际是 {type(fact_key).__name__}"
            )

        redundant = spec.get("redundant") or {}
        if not isinstance(redundant, dict):
            raise DimensionDeclarationError(
                f"维度「{name}」的 redundant 必须是 表名→列名 的映射，实际是 {type(redundant).__name__}"
            )

        bridge = spec.get("bridge")
        if bridge is not None and not isinstance(bridge, dict):
            raise DimensionDeclarationError(
                f"维度「{name}」的 bridge 必须是映射（table/fact_column/dim_column）"
            )

        dim_filter = spec.get("dim_filter") or {}
        if not isinstance(dim_filter, dict):
            raise DimensionDeclarationError(
                f"维度「{name}」的 dim_filter 必须是 列名→取值 的映射"
            )

        dims.append(
            {
                "name": name,
                "dim_table": str(spec.get("dim_table") or ""),
                "dim_key": str(spec.get("dim_key") or ""),
                "value_column": str(spec.get("value_column") or ""),
                "label_column": str(spec["label_column"]) if spec.get("label_column") else None,
                "dim_filter": {str(k): v for k, v in dim_filter.items()},
                # 逐表声明：不在列表里的表 = 该表切不了这个维度
                "fact_key": {str(k): str(v) for k, v in fact_key.items()},
                "redundant": {str(k): str(v) for k, v in redundant.items()},
                "bridge": (
                    {
                        "table": str(bridge.get("table") or ""),
                        "fact_column": str(bridge.get("fact_column") or ""),
                        "dim_column": str(bridge.get("dim_column") or ""),
                    }
                    if bridge
                    else None
                ),
                "note": str(spec.get("note") or "").strip(),
            }
        )

    overrides_raw = raw.get("metric_overrides") or {}
    if not isinstance(overrides_raw, dict):
        raise DimensionDeclarationError("metric_overrides 必须是 指标名→维度名列表 的映射")
    overrides: dict[str, list[str]] = {}
    known = {d["name"] for d in dims}
    for metric, names in overrides_raw.items():
        names = names if isinstance(names, list) else [names]
        for n in names:
            if str(n) not in known:
                raise DimensionDeclarationError(
                    f"metric_overrides 里指标「{metric}」引用了未声明的维度「{n}」"
                )
        overrides[str(metric)] = [str(n) for n in names]

    return {"dimensions": dims, "metric_overrides": overrides}


def _all_dimensions() -> list[dict]:
    return load_dimensions()["dimensions"]


def _find(name: str) -> dict | None:
    for d in _all_dimensions():
        if d["name"] == name:
            return d
    return None


def dimensions_for(metric: str | None) -> list[dict]:
    """返回某个指标可切的维度清单。

    未声明 metric_overrides 的指标，返回**全部**维度。
    这是有意为之，不是漏做裁剪：24 个指标里没有一个只能切部分维度——
    「哪个指标在哪张表上能切哪些维度」已经由每个维度的 fact_key / redundant
    逐表精确表达（例如渠道类型只有 fact_order 支持，汇总表切不了）。
    再加一层按指标的白名单只会重复表达同一事实，两处会漂。

    metric 传 None（或指标未被召回）时同样返回全量：
    调用方拿不到指标名时，给全量维度比给空清单更有用——空清单会让模型
    以为「什么都不能切」，从而放弃 GROUP BY，答非所问。

    返回的每个 dict 的键与 `load_dimensions()` 一致，调用方按需取用。
    """
    override = load_dimensions()["metric_overrides"].get(str(metric or ""))
    if override is None:
        return [dict(d) for d in _all_dimensions()]
    allowed = set(override)
    return [dict(d) for d in _all_dimensions() if d["name"] in allowed]


def _join_hint(dim: dict, table: str | None) -> str:
    """为某个维度在指定事实表上生成连接写法。

    三种情况，按代价从低到高：
      1. redundant 命中 → 直接 GROUP BY，无需 JOIN
      2. 有 fact_key 无 bridge → 一跳：fact.<k> = dim_table.dim_key
      3. 有 bridge → 两跳：fact.<fk> = bridge.<fc> AND bridge.<dc> = dim_key

    **table 不在 fact_key 也不在 redundant 时，返回「不可切」而不是兜底成
    `table.<dim_key>`。** 这是 2026-12-19 实跑发现的缺陷：一级品类在
    dws_store_day 上被兜底成 `dws_store_day.product_id = dim_product.product_id`，
    而该表根本没有 product_id 列；渠道类型同理会写成自连接。
    兜底会把「该表切不了此维度」这个**事实约束**伪装成一个看起来合法的 JOIN，
    正是本声明要消灭的那类错误。table 为 None 时无从判断，给通用主干。
    """
    dim_table = dim["dim_table"]
    value = dim_table + "." + dim["value_column"]

    if table is None:
        # 不知道事实表：只给维度侧与主干键，不给具体的左表列
        fk_hint = " / ".join(f"{t}.{c}" for t, c in dim["fact_key"].items()) or dim["dim_key"]
        path = f"入口键：{fk_hint} → {dim_table}.{dim['dim_key']}"
        if bridge := dim["bridge"]:
            path += f"（经 {bridge['table']}.{bridge['dim_column']} 时用 {bridge['table']}.{bridge['fact_column']} 连接）"
    else:
        # 精确指定事实表：该表能不能切这个维度，是声明里写死的事实
        if table in dim["redundant"]:
            col = dim["redundant"][table]
            return f"{table}.{col} 已冗余，直接 GROUP BY，不必 JOIN {dim_table}"
        if table not in dim["fact_key"]:
            return f"**{table} 不可切此维度**（该表没有此维度的键列）"

        fk = dim["fact_key"][table]
        bridge = dim["bridge"]
        if bridge:
            first = f"{table}.{fk} = {bridge['table']}.{bridge['fact_column']}"
            second = f"{bridge['table']}.{bridge['dim_column']} = {dim_table}.{dim['dim_key']}"
            path = f"两跳：{first} AND {second}"
        else:
            path = f"一跳：{table}.{fk} = {dim_table}.{dim['dim_key']}"

    if dim["dim_filter"]:
        cond = " AND ".join(f"{dim_table}.{k} = {v}" for k, v in dim["dim_filter"].items())
        value = f"{value}（先 WHERE {cond}）"
    return f"{path}；GROUP BY {value}"


def dimension_section(metric: str | None = None, fact_table: str | None = None) -> str:
    """拼【可切维度】段，供 generate_sql 参考。

    fact_table 可传已知的事实表名（如 dws_store_day）以获得精确连接写法；
    传 None 时退化为通用写法。两种情况下维度清单都完整。

    返回空串只在声明为空时发生——正常情况下永不为空。
    """
    dims = dimensions_for(metric)
    if not dims:
        return ""

    lines = [
        "【可切维度】",
        "下列维度均已声明并校验过物理列，可直接用于 GROUP BY。"
        "问句要求「按 X 看」时，X 必须落在这里列出的维度上；"
        "不在清单里的维度不要自行编造列名。",
    ]
    for d in dims:
        label = f"（展示用 {d['dim_table']}.{d['label_column']}）" if d["label_column"] else ""
        lines.append(f"- {d['name']}{label}：{_join_hint(d, fact_table)}")

    return "\n".join(lines)


# ==================== 构建期校验 ====================


def _referenced_columns(dim: dict) -> list[tuple[str, str, str]]:
    """列出这条声明引用到的全部 (表, 列, 用途)，供校验逐项核对。"""
    refs: list[tuple[str, str, str]] = [
        (dim["dim_table"], dim["dim_key"], "dim_key"),
        (dim["dim_table"], dim["value_column"], "value_column"),
    ]
    if dim["label_column"]:
        refs.append((dim["dim_table"], dim["label_column"], "label_column"))
    for col in dim["dim_filter"]:
        refs.append((dim["dim_table"], col, "dim_filter"))
    for table, col in dim["fact_key"].items():
        refs.append((table, col, "fact_key"))
    for table, col in dim["redundant"].items():
        refs.append((table, col, "redundant"))
    bridge = dim["bridge"]
    if bridge:
        refs.append((bridge["table"], bridge["fact_column"], "bridge.fact_column"))
        refs.append((bridge["table"], bridge["dim_column"], "bridge.dim_column"))
    return refs


async def validate_dimensions(repository) -> dict[str, list[str]]:
    """构建期校验：声明里引用的每一列都必须真的存在于 dw。

    一次性收集**全部**缺失项再抛，不逐个试错——修一条跑一次太慢，
    而人看一份完整清单能一次改完。

    repository 需提供 `get_column_types(table_name) -> dict[str, str]`
    （DWMysqlRepository 已有）。表不存在时它自身抛异常，这里捕获后
    把「表不存在」也计入缺失清单，避免一条错表名掩盖其余问题。

    返回 {表名: [列名, ...]} 形式的实际列清单，便于调用方记录/断言。
    """
    dims = _all_dimensions()
    if not dims:
        logger.warning("conf/dimension.yaml 未声明任何维度，跳过校验")
        return {}

    # 1. 收集涉及的表
    tables: set[str] = set()
    for dim in dims:
        for table, _, _ in _referenced_columns(dim):
            if table:
                tables.add(table)

    # 2. 逐个反射列（表不存在 → 记为空列表，后续所有引用都会报缺失）
    actual: dict[str, list[str]] = {}
    for table in sorted(tables):
        try:
            actual[table] = list((await repository.get_column_types(table)).keys())
        except Exception as exc:
            logger.warning("维度校验：读取表 {} 结构失败 -> {}", table, exc)
            actual[table] = []

    # 3. 逐条核对，收集全部缺失
    missing: list[str] = []
    for dim in dims:
        for table, col, usage in _referenced_columns(dim):
            if not table or not col:
                missing.append(f"维度「{dim['name']}」的 {usage} 未填写表名或列名")
                continue
            cols = actual.get(table)
            if cols is None:
                missing.append(f"维度「{dim['name']}」{usage} 引用了未声明的表 {table}")
            elif not cols:
                missing.append(
                    f"维度「{dim['name']}」{usage} 引用的表 {table} 在 dw 中不存在或不可读"
                )
            elif col not in cols:
                hint = _suggest(col, cols)
                missing.append(
                    f"维度「{dim['name']}」{usage} 引用的列 {table}.{col} 不存在"
                    + (f"（是否想写 {hint}？）" if hint else "")
                )

    if missing:
        raise DimensionDeclarationError(
            "conf/dimension.yaml 与物理库不符，共 {} 处：\n  - {}".format(
                len(missing), "\n  - ".join(missing)
            )
        )

    logger.info(
        "维度声明校验通过：{} 个维度，{} 张表，{} 处物理引用全部存在",
        len(dims),
        len(tables),
        sum(len(_referenced_columns(d)) for d in dims),
    )
    return actual


def _suggest(col: str, candidates: list[str]) -> str | None:
    """列名写错时给一个候选，减少一轮「改了再跑」的往返。

    三级策略，按可信度从高到低：
      1. 忽略大小写后完全相等（只差大小写）
      2. 子串包含（`amount` ↔ `order_amount`）
      3. difflib 相似度 ≥ 0.6（`cty` → `city`、`storeid` → `store_id`）
    第 3 级是必需的：手误多是漏/错字母，子串规则对它完全失效
    （"cty" 既不含 "city" 也不被 "city" 包含），2026-12-19 单测实测暴露。
    """
    if not candidates:
        return None
    low = col.lower()
    for c in candidates:
        if c.lower() == low:
            return c
    for c in candidates:
        if low in c.lower() or c.lower() in low:
            return c
    close = difflib.get_close_matches(col, candidates, n=1, cutoff=0.6)
    if close:
        return close[0]
    # 驼峰/下划线互转的常见笔误
    snake = re.sub(r"(?<!^)(?=[A-Z])", "_", col).lower()
    return snake if snake in candidates else None
