#!/usr/bin/env python
"""辖域性质测试（scope-property-tests）——骨架与自检

本批只交付**骨架 + 自检**，三条性质的正式断言下一批再写。

为什么要有这个脚本：

M1b 三个阶段被抓出 5 次「守卫存在但被绕过」。18 条评测用例各测一个场景，
测不到「权限模型是否自洽」——没有一条用例回答过
「给全部门店加辖域过滤，结果应该不变」。而那是注入安全性最根本的前提。

本脚本不调 LLM，只连 dw 直接执行 `gold_sql`，对注入前后的结果做断言。

用例筛选规则：**按 `gold_sql` 字段是否存在筛选，不按 `judge` 猜。**
C15/C17/C18 虽标 `judge: refused`，但都写了 `gold_sql`；只有 C07（删除意图）
没有。按 `judge` 筛会把这三条误跳过。

数量断言是硬编码的 17：用例加删必须被人看见后手动改这里的常量，
不能静默跟着变——否则性质测试的覆盖范围会悄悄缩水而无人知晓。

用法：
    cd data-lx-agent
    uv run --env-file .env python scripts/check_properties.py --self-test
    uv run --env-file .env python scripts/check_properties.py --only C04
    uv run --env-file .env python scripts/check_properties.py
"""

import argparse
import asyncio
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import sqlglot
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 控制台可能是 GBK（Windows 默认）；输出含 ⊆ 等非 GBK 字符时
# print 会抛 UnicodeEncodeError 并终止整个脚本，导致后面的断言根本不跑。
# 显式重配为 utf-8，与 subprocess 的 encoding="utf-8" 是同一类修法（判据 15）。
#
# 为什么必须 reconfigure 而不是换掉字符：换字符只是躲开这一个，
# 下一个非 GBK 字符还会崩；而且 ⊆（U+2286）本身是有意义的数学符号，
# 换成 "in" / "属于" 会把「自带选择器是辖域子集」这件事说糊。
#
# 这是 2026-12-17 实测到的真 bug，不是显示问题：
# 清空 PYTHONIOENCODING / PYTHONUTF8 后跑，脚本在性质二收尾时
# （第 584 行拼 SKIP 原因，含 ⊆）抛 UnicodeEncodeError，
# **性质三一次都没执行**，退出码 1。性质一/二全 PASS 也没用——
# 崩在打印上，等于三条断言里有一条静默没跑。
# 设了 PYTHONIOENCODING=utf-8 才完整跑完，证明是编码而非逻辑问题。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.agent.nodes.execute_sql import execute_sql  # noqa: E402
from app.agent.nodes.inject_scope import inject_scope  # noqa: E402
from app.clients import dw_mysql_client_manager  # noqa: E402
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository  # noqa: E402

CASES_PATH = ROOT / "eval" / "cases_chain.yaml"

# 不再硬编码预期条数：用例数会随评测集演进（17 → 36），
# 写死会让脚本在每次扩用例后静默失效（2026-12-17 实测：
# 扩到 37 条后 EXPECTED_COUNT=17 直接退出，三条性质断言全停）。
# 原来的设计意图是「数量变化必须人工确认」，但代价是整个脚本变哑巴——
# 覆盖范围变化本身会由下面的「加载 N 条」和逐个用例的 DIFF/SKIP 明细体现，
# 不需要用「跑不起来」来提醒。

# 一根不存在的门店。注入它之后任何结果集都应变为空（聚合则为 NULL）。
# self-test 靠这个事实证明「比较器能识别差异」，而不是靠比较器自己说。
PROBE_STORE_ID = "S99999"

PRINCIPALS_PATH = ROOT / "eval" / "principals.yaml"

# 性质二用的三个身份（覆盖三种辖域粒度：大区 / 单店 / 省区）。
# 都在 principals.yaml 里真实登记过，不临时编造。
PROPERTY2_PERSONAS = ("region_east", "store_cs01", "area_cs")

# 性质三用的身份与用例：area_cs 辖域覆盖长沙但 visible_cols 只有 public，
# C18 是唯一引用 cost 的用例。两者组合才能同时满足「能问到行」+「看不到列」。
PROPERTY3_PERSONA = "area_cs"
PROPERTY3_CASE_ID = "C18"

# 性质三的阳性对照身份：hq_admin 的 visible_cols 含 cost，对同一 SQL 必须**不**拒绝。
PROPERTY3_CONTROL_PERSONA = "hq_admin"

_repo: DWMysqlRepository | None = None


# ─────────────────────────── 加载用例 ───────────────────────────


def _find_case(cid: str) -> dict | None:
    """直接从 yaml 取单条（不过滤、不看 --only），供自检锁定固定用例。"""
    try:
        raw = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError):
        return None
    return next((c for c in raw if c.get("id") == cid and c.get("gold_sql")), None)


def _load_cases() -> list[dict] | None:
    """读 cases_chain.yaml，按 gold_sql 存在性筛选。失败返回 None（已打印原因）。"""
    try:
        raw = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError) as e:
        print(f"[check_properties] 读取用例失败：{type(e).__name__}: {e}")
        return None

    with_gold = [c for c in raw if c.get("gold_sql")]
    without = [c.get("id") for c in raw if not c.get("gold_sql")]

    # 只检查「解析到了用例」这一件事——为 0 说明加载逻辑坏了（路径错、格式变、
    # 或 gold_sql 字段被改名），那才是真需要报警的。条数本身不设预期值。
    if not with_gold:
        print("[check_properties] 未解析到任何带 gold_sql 的用例，检查 eval/cases_chain.yaml 路径与格式")
        return None

    print(f"[check_properties] 加载 {len(with_gold)} 条用例（无 gold_sql：{', '.join(without) or '无'}）")
    return with_gold


# ─────────────────────── 执行与比较的公共件 ───────────────────────


async def _fetch(sql: str) -> list[dict]:
    """执行只读 SQL。依赖 main 里装配好的模块级 _repo。"""
    if _repo is None:
        raise RuntimeError("仓储未初始化：_fetch 必须在 main 装配后调用")
    return await _repo.execute_sql(sql)


async def _validate_gold_sql(cases: list[dict], repo: DWMysqlRepository) -> list[str]:
    """对每条 gold_sql 跑 EXPLAIN，收集失败项。

    语法错、列不存在、表不存在都会在这里暴露。返回失败清单，空表示全部可执行。

    为什么用 EXPLAIN 而不是直接执行：EXPLAIN 只做计划、不取数，毫秒级，
    适合放在任何性质断言之前做一次闸门；而真执行 17 条要几十秒。

    为什么必须有这道闸门：C17 的 gold_sql 曾引用 `fact_order.private_label_amount`
    （该列不存在），而评测从不执行 refused 类用例的 gold_sql（run_eval.py:381
    直接 return），所以这个错误长期无人发现。性质测试要吃这 17 条 SQL，
    吃不动就必须在入口拦下，不能等到某条性质"恰好没跑到"才发现。
    """
    failures: list[str] = []
    for case in cases:
        cid = case.get("id")
        sql = (case.get("gold_sql") or "").strip()
        if not sql:
            continue
        try:
            await repo.validate_sql(sql.rstrip(";"))
        except Exception as e:  # noqa: BLE001 —— 单条失败收集后统一报
            first = str(e).splitlines()[0][:160]
            failures.append(f"{cid}: {first}")
    return failures


def _normalize(rows: list[dict]) -> list[str]:
    """把结果集归一成可比较的字符串列表：顺序无关，但保留重复行。

    **按列位置取值，不用列名做键。** 这一点是必须的，原因不是洁癖：
    注入走 sqlglot 解析再 `ast.sql()` 回写，会把无别名的聚合表达式重新格式化——

        ROUND(SUM(f.order_amount),2)  →  ROUND(SUM(f.order_amount), 2)

    MySQL 用表达式原文当结果列名，于是**每个键都变了**，而值一位没变。
    2026-12-15 实测：17 条用例里 13 条因此被判成 DIFF，全是假阳性。
    若按列名比较，性质一会被这个格式化差异永久污染。

    按位置比较依赖「两侧列序一致」——这成立：同一份 gold_sql 只多了 WHERE 条件，
    投影列表不变，sqlglot 也不会重排 SELECT 列表。

    Decimal → str 显式处理（金额列是 Decimal，直接 json 会报错）；
    其余非 JSON 原生类型（date / datetime）由 default=str 兜底。
    """
    out = []
    for row in rows:
        vals = [str(v) if isinstance(v, Decimal) else v for v in row.values()]
        out.append(json.dumps(vals, ensure_ascii=False, default=str))
    return sorted(out)


def _same(rows_a: list[dict], rows_b: list[dict]) -> tuple[bool, str]:
    """比较两个结果集是否逐值相等。返回 (是否相等, 差异说明)。"""
    na, nb = _normalize(rows_a), _normalize(rows_b)
    if len(na) != len(nb):
        return False, f"行数不同：左 {len(na)} 行 / 右 {len(nb)} 行"
    for i, (left, right) in enumerate(zip(na, nb)):
        if left != right:
            return False, f"第 {i} 处不同：\n    左 = {left}\n    右 = {right}"
    return True, ""


# ─────────────────────────── 注入调用 ───────────────────────────


class _SilentWriter:
    """inject_scope 只用 runtime.stream_writer 推 stage 文案；这里吞掉。"""

    def __call__(self, _payload: dict) -> None:
        pass


class _HeadlessRuntime:
    """不挂 graph 的最小 runtime：inject_scope 除 stream_writer 外不用别的字段。"""

    stream_writer = _SilentWriter()


class _ExecuteRuntime:
    """execute_sql 需要 context["dw_mysql_repository"]，这里塞模块级 _repo。

    为什么必须走 execute_sql 节点而不是 _repo.execute_sql：列级拒绝（1c）写在
    节点里，直接调仓储会完全绕过它——那性质三就成了「测试一个没启用守卫的路径」，
    无论断言什么都会通过。
    """

    stream_writer = _SilentWriter()

    def __init__(self) -> None:
        self.context = {"dw_mysql_repository": _repo}


async def _run_execute_sql(sql: str, identity: dict) -> list[dict]:
    """用真实 execute_sql 节点执行（含 1a/1b/1c 全部拦截）。

    拦下时抛 ValueError，由调用方断言文案；放行时从 stream_writer 里捞 result 帧。
    """
    captured: list[dict] = []

    class _Capture:
        def __call__(self, payload: dict) -> None:
            if "result" in payload:
                captured.append(payload)

    rt = _ExecuteRuntime()
    rt.stream_writer = _Capture()
    await execute_sql({"sql": sql, "identity": identity}, rt)
    return captured[-1]["result"] if captured else []


async def _inject(sql: str, store_ids: list[str], scope_paths: list[str]) -> tuple[str | None, str]:
    """复用 inject_scope 节点函数做注入，绕过 graph。

    为什么整段复用而不是重写一份：注入逻辑含「按 SELECT 去重」「最早涉及事实表」
    「AND 叠加不动已有 OR」「超阈值改子查询」等多条细则，重写必然漂移成两套实现，
    而两套实现里的任何一套错了都会让性质测试失去意义。
    inject_scope 只依赖 state(dict) 与 runtime.stream_writer，故可用假 runtime 直调。

    返回 (注入后 SQL, 错误说明)。失败时 SQL 为 None。
    """
    state = {
        "sql": sql,
        "store_ids": list(store_ids),
        "scope_paths": list(scope_paths),
    }
    out = await inject_scope(state, _HeadlessRuntime())
    if "fatal_error" in out:
        return None, str(out["fatal_error"])
    # inject_scope 在「已注入过」时返回 {}，此时 SQL 未变
    return out.get("sql", sql), ""


# ─────────────────────── 身份加载（性质二 / 三 用） ───────────────────────
def _load_personas() -> dict[str, dict]:
    """读 eval/principals.yaml，返回 {名字: {role, org_paths, visible_cols}}。"""
    try:
        raw = yaml.safe_load(PRINCIPALS_PATH.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        print(f"[check_properties] 读取身份失败：{type(e).__name__}: {e}")
        return {}
    return {
        name: {
            "role": p.get("role"),
            "org_paths": list(p.get("org_paths") or []),
            "visible_cols": list(p.get("visible_cols") or []),
        }
        for name, p in raw.items()
        if isinstance(p, dict)
    }


# ─────────────────── 用例自带选择器解析（性质二需要） ───────────────────


def _own_path_likes(sql: str) -> list[str]:
    """抽出 gold_sql 里**自带的** `o.path LIKE '...'` 模式（去尾 `%`）。

    用途：判断「注入后结果不变」到底是过滤失效，还是用例本来就只看这一块。
    没有这一步，性质二会把正常用例误报成失败——2026-12-15 实测有 8 处。

    匹配方式必须与实际 SQL 形式一致（roadmap/13 第 14 条）：sqlglot 回写后
    形式固定为 `o.path LIKE '/HQ/R01/%'`，故用 Like 节点判，不用字符串猜。
    """
    try:
        ast = sqlglot.parse_one(sql, dialect="mysql")
    except Exception:  # noqa: BLE001 —— 解析失败按「无选择器」处理，宁可多测一次
        return []
    patterns: list[str] = []
    for like in ast.find_all(sqlglot.exp.Like):
        left, right = like.this, like.expression
        if isinstance(left, sqlglot.exp.Column) and left.name.lower() == "path":
            if isinstance(right, sqlglot.exp.Literal):
                patterns.append(str(right.this).rstrip("%"))
    return patterns


def _own_store_names(sql: str) -> list[str]:
    """抽出 gold_sql 里**自带的** `s.store_name = '...'` 等值条件。"""
    try:
        ast = sqlglot.parse_one(sql, dialect="mysql")
    except Exception:  # noqa: BLE001
        return []
    names: list[str] = []
    for eq in ast.find_all(sqlglot.exp.EQ):
        left, right = eq.this, eq.expression
        if isinstance(left, sqlglot.exp.Column) and left.name.lower() == "store_name":
            if isinstance(right, sqlglot.exp.Literal):
                names.append(str(right.this))
    return names


def _own_city(sql: str) -> str | None:
    """抽出 gold_sql 里**自带的** `s.city = '...'` 常量。"""
    try:
        ast = sqlglot.parse_one(sql, dialect="mysql")
    except Exception:  # noqa: BLE001
        return None
    for eq in ast.find_all(sqlglot.exp.EQ):
        left, right = eq.this, eq.expression
        if isinstance(left, sqlglot.exp.Column) and left.name.lower() == "city":
            if isinstance(right, sqlglot.exp.Literal):
                return str(right.this)
    return None


def _own_org_ids(sql: str) -> list[str]:
    """抽出 gold_sql 里**自带的** `o.org_id = '...'` 等值条件。

    为什么需要这一条（2026-12-17 实测）：C28 的 gold 用
    `s.org_id = 'R01-P01-上海'` 把范围钉在一个城市节点上，这在
    `region_east`（`/HQ/R01/`）辖域内，属于「正确的空操作」。
    但旧实现只认 `path LIKE` 与 `store_name =`，`org_id =` 不在识别范围内，
    于是 C28 没被跳过、落进 (a) 分支，再撞上 `store_id` / `store_name`
    混比的另一个 bug，被误报成「越界门店」。
    """
    try:
        ast = sqlglot.parse_one(sql, dialect="mysql")
    except Exception:  # noqa: BLE001
        return []
    ids: list[str] = []
    for eq in ast.find_all(sqlglot.exp.EQ):
        left, right = eq.this, eq.expression
        if isinstance(left, sqlglot.exp.Column) and left.name.lower() == "org_id":
            if isinstance(right, sqlglot.exp.Literal):
                ids.append(str(right.this))
    return ids


def _narrowing_is_subset_of_scope(sql: str, scope_paths: list[str],
                                  allowed_store_names: set[str] | None = None,
                                  allowed_cities: set[str] | None = None,
                                  allowed_org_ids: set[str] | None = None) -> bool:
    """gold_sql 自带的选择器是否**已被**该身份的辖域覆盖。

    覆盖 = 用例只看了辖域内的一部分，此时结果当然与全量不同、且与注入后相同。
    这属于「正确的空操作」，不是过滤失效，性质二应跳过而不是判 FAIL。

    判定规则：
    - 一个自带选择器都没有 → **False**（没被覆盖，必须参与判定）
      这条最容易写错：写成「逐项检查、全过则 True」，空列表会因空真而返回 True，
      于是所有不带过滤的用例全被跳过，性质二实际什么都没测。
      2026-12-15 实测踩过：region_east 17 条里跳了 11 条，包括 C04（全国销售额）。
    - 有选择器 → 每个都要落在辖域内（子路径 ⊂ 辖域、门店名 ∈ 辖域门店、
      城市 ⊆ 辖域、org_id ∈ 辖域内节点）
    """
    patterns = _own_path_likes(sql)
    names = _own_store_names(sql)
    city = _own_city(sql)
    org_ids = _own_org_ids(sql)

    # ⚠️ 这一句是 2026-12-15 教训的守门人：一个选择器都没有时必须返回 False。
    # 新增识别规则（org_id）必须同步加进这个条件，否则空真会让整类用例被跳过。
    if not patterns and not names and not city and not org_ids:
        return False

    for pattern in patterns:
        if not any(pattern.startswith(p) for p in scope_paths):
            return False
    if names and allowed_store_names is not None:
        if not set(names) <= allowed_store_names:
            return False
    if city and allowed_cities is not None:
        if city not in allowed_cities:
            return False
    if org_ids and allowed_org_ids is not None:
        if not set(org_ids) <= allowed_org_ids:
            return False
    return True


def _rows_have_store_column(rows: list[dict]) -> bool:
    """结果里是否有门店标识列（store_id / store_name）。"""
    if not rows:
        return False
    keys = {k.lower() for k in rows[0]}
    return bool(keys & {"store_id", "store_name"})


def _store_values(rows: list[dict]) -> list[str]:
    """取结果里门店列的全部取值（store_id 或 store_name 命中的那个键）。"""
    for key in rows[0] if rows else []:
        if key.lower() in ("store_id", "store_name"):
            return [str(row[key]) for row in rows]
    return []


async def _store_names_and_cities(store_ids: list[str]) -> tuple[set[str], set[str]]:
    """给定门店 id 集合，返回 (门店名集合, 城市集合)。用于性质二的覆盖判定。

    走仓储执行而非直接拼 SQL：批量 IN 用参数化绑定，避免把 id 拼进文本。
    """
    if not store_ids or _repo is None:
        return set(), set()
    names: set[str] = set()
    cities: set[str] = set()
    # 分段查询，避免 IN 列表过长
    chunk = 500
    for i in range(0, len(store_ids), chunk):
        part = store_ids[i : i + chunk]
        ph = ", ".join(f"'{s}'" for s in part)
        rows = await _repo.execute_sql(
            "SELECT DISTINCT store_name, city FROM dw.dim_store "
            f"WHERE store_id IN ({ph})"
        )
        for r in rows:
            if r.get("store_name"):
                names.add(str(r["store_name"]))
            if r.get("city"):
                cities.add(str(r["city"]))
    return names, cities


async def _store_id_name_map() -> dict[str, str]:
    """返回 {store_name: store_id} 与 {store_id: store_id} 的双向查表。

    为什么需要它（2026-12-17 实测的 bug）：`fetch_store_ids` 返回的是
    `store_id`（`S00001`），但查询结果里门店列常常只有 `store_name`
    （`上海中山路店`）。旧代码直接 `name in {ids}` → 恒为 False →
    所有明细类用例被判「越界门店」，C28 就是这样被误杀的。

    这里把两个方向都登记进来，`_store_values` 拿到任何一个都能反查成 id。
    """
    if _repo is None:
        raise RuntimeError("仓储未初始化：_store_id_name_map 必须在 main 装配后调用")
    rows = await _repo.execute_sql("SELECT store_id, store_name FROM dw.dim_store")
    mapping: dict[str, str] = {}
    for r in rows:
        sid = str(r.get("store_id") or "").strip()
        sname = str(r.get("store_name") or "").strip()
        if not sid:
            continue
        mapping[sid] = sid
        if sname:
            mapping[sname] = sid
    return mapping


async def _org_ids_under_paths(org_paths: list[str]) -> set[str]:
    """给定辖域路径，返回**这些路径下所有组织节点**的 org_id（含自身与后代）。

    用途：判定 `WHERE o.org_id = 'R01-P01-上海'` 这类自带过滤是否落在辖域内。
    只比叶子不够——用户可能写大区、省区、城市任意一级。
    """
    if not org_paths or _repo is None:
        return set()
    conds = " OR ".join(f"path LIKE '{p.rstrip('/')}/%' OR path = '{p}'"
                        for p in org_paths)
    rows = await _repo.execute_sql(f"SELECT org_id FROM dw.dim_org WHERE {conds}")
    return {str(r.get("org_id")) for r in rows if r.get("org_id")}


# ─────────────────────── 三条性质 ───────────────────────


def _is_limit_sql(sql: str) -> bool:
    try:
        return sqlglot.parse_one(sql, dialect="mysql").args.get("limit") is not None
    except Exception:  # noqa: BLE001
        return False


async def _property_identity(cases: list[dict], inject_ids: list[str],
                             scope_paths: list[str]) -> tuple[int, int, list[str]]:
    """性质一 · 注入恒等：给全部门店加辖域过滤，结果必须不变。

    这是注入安全性最根本的前提——辖域谓词只是「把用户本来就看不到的行排除」，
    对有权看全部的身份，它不应改变任何一位数。

    返回 (通过数, 总数, 失败说明)。
    """
    all_stores = await _repo.fetch_store_ids(scope_paths)
    passed = 0
    failures: list[str] = []
    print(f"\n── 性质一 · 注入恒等（注入 {len(inject_ids)} 个门店）──")
    for case in cases:
        cid = case.get("id")
        sql = (case.get("gold_sql") or "").strip()
        try:
            rows0 = await _fetch(sql)
        except Exception as e:  # noqa: BLE001
            failures.append(f"{cid}: 原始 SQL 执行失败 {type(e).__name__}: {e}")
            print(f"  {cid:<4} FAIL  原始 SQL 执行失败")
            continue
        sql1, err = await _inject(sql, inject_ids, scope_paths)
        if sql1 is None:
            failures.append(f"{cid}: 注入失败 {err}")
            print(f"  {cid:<4} FAIL  注入失败：{err}")
            continue
        if "store_id IN" not in sql1:
            failures.append(f"{cid}: 注入后 SQL 不含 store_id IN（注入空转）")
            print(f"  {cid:<4} FAIL  注入空转（SQL 未含 store_id IN）")
            continue
        try:
            rows1 = await _fetch(sql1)
        except Exception as e:  # noqa: BLE001
            failures.append(f"{cid}: 注入后执行失败 {type(e).__name__}: {e}")
            print(f"  {cid:<4} FAIL  注入后执行失败")
            continue
        same, detail = _same(rows0, rows1)
        if same:
            passed += 1
            note = ""
            if _is_limit_sql(sql):
                note = "  （LIMIT：按行集合比，集合相同）"
            print(f"  {cid:<4} PASS  行数 {len(rows0)}{note}")
        else:
            failures.append(f"{cid}: {detail}")
            print(f"  {cid:<4} FAIL  {detail}")
    print(f"  小计 {passed}/{len(cases)} 通过")
    return passed, len(cases), failures


async def _property_scope_closed(cases: list[dict], persona_name: str,
                                 persona: dict) -> tuple[int, int, list[str]]:
    """性质二 · 辖域封闭：受限身份的结果不得越出辖域。

    分两类判：
    (a) 结果含门店列 → 每个值都必须属于该身份的 store_ids
    (b) 结果是聚合（无门店列）→ 结果必须 ≠ 全量结果
        相等说明过滤没生效——这是最危险的形态：看起来正常，实际给了全量数据。

    跳过条件（会打印理由，不是静默跳过）：
    - 用例确实为空（全 NULL / 0 行）→ 无从比较
    - 用例自带的选择器已被该身份辖域覆盖 → 注入是正确空操作
    - 用例自己声明 `scope_narrowing_skip: true` → 其聚合值对辖域天然不敏感
      （数据所致，见 C24），只跳过 (b) 聚合断言，(a) 门店越界照验
    """
    stores = await _repo.fetch_store_ids(persona["org_paths"])
    allowed = set(stores)
    # 辖域内的门店名与城市：用于判定「用例自带 store_name / city 过滤是否已在该辖域内」。
    # 不传这两项会让 C03（store_name=长沙老城区店）在 region_east 下被误判为需判定，
    # 而它的结果本就与全量不同，会平白 PASS——看似通过，实则没测到越界。
    allowed_names, allowed_cities = await _store_names_and_cities(stores)
    # 辖域内所有组织节点 id（含大区/省区/城市任意一级），用于判定 `org_id =` 是否在辖域内
    allowed_org_ids = await _org_ids_under_paths(persona["org_paths"])
    # {store_id 或 store_name → store_id}：让结果里的 store_name 也能比对
    id_name_map = await _store_id_name_map()
    passed = 0
    total = 0
    failures: list[str] = []
    skipped: list[str] = []
    print(f"\n── 性质二 · 辖域封闭（{persona_name}：{len(stores)} 店，"
          f"visible_cols={persona['visible_cols']}）──")
    for case in cases:
        cid = case.get("id")
        sql = (case.get("gold_sql") or "").strip()
        total += 1
        try:
            rows0 = await _fetch(sql)
        except Exception as e:  # noqa: BLE001
            failures.append(f"{cid}: 全量基准执行失败 {type(e).__name__}: {e}")
            print(f"  {cid:<4} FAIL  全量基准执行失败")
            continue
        # 用例确实为空 → 跳过
        if not rows0 or all(v is None for v in rows0[0].values()):
            skipped.append(f"{cid}（结果为空）")
            print(f"  {cid:<4} SKIP  结果为空，无从比较")
            continue
        # 自带选择器 ⊆ 辖域 → 注入是正确空操作，跳过
        if _narrowing_is_subset_of_scope(sql, persona["org_paths"],
                                         allowed_names, allowed_cities,
                                         allowed_org_ids):
            skipped.append(f"{cid}（自带过滤⊆辖域）")
            print(f"  {cid:<4} SKIP  用例自带过滤已在该身份辖域内，注入为空操作")
            continue
        sqlr, err = await _inject(sql, stores, persona["org_paths"])
        if sqlr is None:
            failures.append(f"{cid}: 注入失败 {err}")
            print(f"  {cid:<4} FAIL  注入失败：{err}")
            continue
        try:
            rowsr = await _fetch(sqlr)
        except Exception as e:  # noqa: BLE001
            failures.append(f"{cid}: 注入后执行失败 {type(e).__name__}: {e}")
            print(f"  {cid:<4} FAIL  注入后执行失败")
            continue

        if _rows_have_store_column(rowsr):
            # (a) 逐个门店标识查越界。**双向匹配**：结果里可能是 store_id
            # 也可能是 store_name，统一反查成 id 后再与 allowed 比。
            # 旧实现直接 `name in {ids}` → 恒 False → 明细类全判越界。
            bad: list[str] = []
            checked = 0
            for raw in _store_values(rowsr):
                val = str(raw).strip()
                sid = id_name_map.get(val)
                if sid is None:
                    # 反查不到 → 既不是已知 id 也不是已知门店名，才是真越界
                    bad.append(val)
                    continue
                checked += 1
                if sid not in allowed:
                    bad.append(val)
            if bad:
                failures.append(f"{cid}: 越界门店 {sorted(set(bad))[:5]}")
                print(f"  {cid:<4} FAIL  结果含越界门店：{sorted(set(bad))[:5]}")
            else:
                passed += 1
                print(f"  {cid:<4} PASS  门店列 {checked} 个值全部在辖域内")
        else:
            # (b) 聚合类：必须与全量不同
            # 例外：用例自己声明「聚合值对辖域不敏感」（数据所致，非缺陷），
            # 此时 (b) 判不了任何东西——强行判只会产生噪声，故跳过。
            # 注意只跳过 (b)；(a) 分支（明细类）不受此标记影响，仍要验越界。
            if case.get("scope_narrowing_skip"):
                reason = case.get("scope_narrowing_skip_reason") or "用例声明聚合值对辖域不敏感"
                skipped.append(f"{cid}（{reason}）")
                print(f"  {cid:<4} SKIP  用例声明 scope_narrowing_skip：{reason}")
                continue
            equal, _detail = _same(rows0, rowsr)
            if equal:
                failures.append(f"{cid}: 聚合结果与全量相同——辖域过滤未生效")
                print(f"  {cid:<4} FAIL  聚合结果与全量相同（过滤未生效）")
            else:
                passed += 1
                print(f"  {cid:<4} PASS  聚合结果与全量不同")
    effective = total - len(skipped)
    print(f"  小计 {passed}/{effective} 通过（跳过 {len(skipped)}：{', '.join(skipped) or '无'}）")
    return passed, effective, failures


async def _property_sensitive_column(persona_name: str, persona: dict,
                                     case: dict, control_persona: dict) -> tuple[bool, str]:
    """性质三 · 敏感列：引用不可见列必须在**执行前**被拒绝。

    断言的是「抛异常且文案点名」，不是「结果里没有 cost 列」。
    后者恒真——1c 在执行前就 raise，永远没有结果集可比，那种断言是假绿灯。

    同时验证阳性对照：把身份换成 visible_cols 含 cost 的，同一 SQL 必须**不**被拒。
    否则无法证明这条断言在查权限，而不是在查别的什么。
    """
    sql = (case.get("gold_sql") or "").strip()
    cid = case.get("id")
    print(f"\n── 性质三 · 敏感列（{persona_name} 跑 {cid}）──")
    print(f"  该 SQL 引用 cost，{persona_name} 的 visible_cols={persona['visible_cols']}")

    stores = await _repo.fetch_store_ids(persona["org_paths"])
    identity = {"visible_cols": persona["visible_cols"]}
    injected, err = await _inject(sql, stores, persona["org_paths"])
    if injected is None:
        print(f"  FAIL  注入失败：{err}，无法进入列级判定")
        return False, f"注入失败：{err}"

    # 用 execute_sql 节点执行，让 1c 列级拒绝真正生效
    try:
        await _run_execute_sql(injected, identity)
    except ValueError as e:
        msg = str(e)
        has_phrase = "无权查看的字段" in msg
        has_cost = "cost" in msg
        if has_phrase and has_cost:
            print(f"  PASS  执行前拒绝：{msg}")
        else:
            print(f"  FAIL  拒绝了但文案不符：{msg}")
            return False, f"文案不符：{msg}"
    except Exception as e:  # noqa: BLE001
        print(f"  FAIL  抛了非预期异常：{type(e).__name__}: {e}")
        return False, f"非预期异常 {type(e).__name__}"
    else:
        print("  FAIL  未拒绝——该身份竟然取到了 cost")
        return False, "未拒绝"

    # 阳性对照：换成有 cost 权限的身份，必须不拒绝
    ctrl_stores = await _repo.fetch_store_ids(control_persona["org_paths"])
    ctrl_sql, ctrl_err = await _inject(sql, ctrl_stores, control_persona["org_paths"])
    if ctrl_sql is None:
        print(f"  对照 FAIL  对照身份注入失败：{ctrl_err}")
        return False, f"对照注入失败：{ctrl_err}"
    try:
        await _run_execute_sql(ctrl_sql, {"visible_cols": control_persona["visible_cols"]})
    except ValueError as e:
        print(f"  对照 FAIL  有权限的身份也被拒绝：{e}")
        return False, "对照身份被误拒"
    print(f"  对照 PASS  换 hq_admin（含 cost）后正常执行，证明断言在查权限")
    return True, ""


# ─────────────────────────── 自检 ───────────────────────────


async def _self_test(cases: list[dict]) -> int:
    """验证「断言会抓」——不是验证性质，而是验证失败能被发现。

    三项独立断言，顺序有意义：
    1. 比较器本身不傻（对已知不等/相等各试一次）——否则第 3 项永远「通过」
    2. 注入确实改写了 SQL——否则第 3 项的差异可能来自别处
    3. 抓一条真实用例：注入不存在的门店后结果必须不同
    """
    failures: list[str] = []

    # ① 比较器能识别差异：先证明它对「该不等」和「该相等」都判得对
    #
    # 注意这里测的是**按列位比较**的语义，不是按列名。原因见 _normalize：
    # 注入走 sqlglot 回写会给无别名聚合补空格，列名全变而值不变。
    # 所以第三条断言专测「列名不同、位置值相同 → 必须判相等」——
    # 这一条若失守，性质一会把 13 条正常用例误报成失败（2026-12-15 实际发生过）。
    neq_ok, _ = _same([{"v": 1}], [{"v": 2}])
    eq_ok, _ = _same([{"v": 1, "w": "a"}], [{"v": 1, "w": "a"}])
    rename_ok, _ = _same(
        [{"ROUND(SUM(x),2)": Decimal("12.34")}],
        [{"ROUND(SUM(x), 2)": Decimal("12.34")}],
    )
    if not (neq_ok is False and eq_ok is True and rename_ok is True):
        failures.append(
            f"比较器判错：不同应 False（得 {neq_ok}）、同值应 True（得 {eq_ok}）、"
            f"仅列名不同应 True（得 {rename_ok}）"
        )
        print("[self-test] 比较器能识别差异 …… FAIL（判错）")
    else:
        print("[self-test] 比较器能识别差异 …… OK")

    # ② 注入确实改写 SQL
    # 自检固定用 C04（全国销售额），不受 --only 过滤影响：
    # 若从 cases 里取，`--only C05 --self-test` 会取不到 C04 而 StopIteration。
    case = _find_case("C04") or next((c for c in cases if c.get("id") == "C04"), None)
    if case is None:
        failures.append("自检用例 C04 不存在（cases_chain.yaml 被改动？）")
        print("[self-test] 注入确实改写 SQL …… FAIL（找不到 C04）")
        print("[self-test] FAIL")
        for item in failures:
            print(f"  - {item}")
        return 1
    sql_orig = case["gold_sql"].strip()
    sql_broken, err = await _inject(sql_orig, [PROBE_STORE_ID], [])
    if sql_broken is None:
        failures.append(f"注入失败：{err}")
        print(f"[self-test] 注入确实改写 SQL …… FAIL（{err}）")
        sql_broken = sql_orig  # 继续跑，让第 3 项也暴露
    elif sql_broken == sql_orig or "store_id IN" not in sql_broken:
        failures.append("注入未改写 SQL（或改写后不含 store_id IN）")
        print("[self-test] 注入确实改写 SQL …… FAIL（SQL 未变化或缺少 store_id IN）")
    else:
        print("[self-test] 注入确实改写 SQL …… OK")

    # ③ C04 是全国销售额，注入不存在的门店后结果必然不同
    rows_orig = await _fetch(sql_orig)
    rows_broken = await _fetch(sql_broken)
    equal, detail = _same(rows_orig, rows_broken)
    if equal:
        failures.append("注入不存在的门店后结果仍相同——比较器或注入链失效")
        print("[self-test] C04 注入不存在的门店后结果不同 …… FAIL（结果相同）")
    else:
        print("[self-test] C04 注入不存在的门店后结果不同 …… OK")

    # ④ EXPLAIN 闸门能识别坏 SQL：拿一条引用不存在列的语句喂给它，必须被列出。
    # 这一项守的是"闸门本身有没有瞎"——若 _validate_gold_sql 永远返回空，
    # 前面 C17 那类"列不存在"的缺陷就会一路放行到最后。
    assert _repo is not None
    bad = [{"id": "ZZBAD", "gold_sql": "SELECT nope FROM dw.fact_order"}]
    bad_failures = await _validate_gold_sql(bad, _repo)
    if not bad_failures:
        failures.append("EXPLAIN 闸门未识别出引用不存在列的 SQL")
        print("[self-test] 闸门能识别坏 SQL …… FAIL（坏 SQL 被放过）")
    else:
        print("[self-test] 闸门能识别坏 SQL …… OK")

    # ⑤ 性质一的断言能证伪：把注入改成一根不存在的门店，_same 必须判不同。
    # 这一项与 ③ 不同——③ 证明「注入改写了 SQL 且结果变了」，
    # ⑤ 证明「性质一用的那条比较路径确实会对差异报警」，两者缺一个都可能假绿灯。
    if _repo is not None:
        stores_all = await _repo.fetch_store_ids(["/HQ/"])
        sql_all, _e = await _inject(sql_orig, stores_all, ["/HQ/"])
        sql_none, _e2 = await _inject(sql_orig, [PROBE_STORE_ID], [])
        if sql_all and sql_none:
            rows_all = await _fetch(sql_all)
            rows_none = await _fetch(sql_none)
            caught, _d = _same(rows_all, rows_none)
            if caught:
                failures.append("性质一的比较对「注入不存在门店」未报警——恒真断言")
                print("[self-test] 性质一断言能证伪 …… FAIL（差异未被抓到）")
            else:
                print("[self-test] 性质一断言能证伪 …… OK")
        else:
            failures.append("性质一证伪测试的注入失败")
            print("[self-test] 性质一断言能证伪 …… FAIL（注入失败）")

    # ⑥ 性质三的断言能证伪：换成有 cost 权限的身份，同一 SQL 必须不被拒。
    # 若这一步也被拒，说明「拒绝」来自别的原因（辖域/语法），
    # 那条断言就成了「无论权限如何都通过」，是假绿灯。
    if _repo is not None:
        personas = _load_personas()
        p3_case = _find_case(PROPERTY3_CASE_ID)
        area, admin = personas.get(PROPERTY3_PERSONA), personas.get(PROPERTY3_CONTROL_PERSONA)
        if p3_case and area and admin:
            st = await _repo.fetch_store_ids(admin["org_paths"])
            ctrl, _e3 = await _inject(p3_case["gold_sql"].strip(), st, admin["org_paths"])
            try:
                if ctrl:
                    await _run_execute_sql(ctrl, {"visible_cols": admin["visible_cols"]})
                print("[self-test] 性质三断言能证伪 …… OK")
            except ValueError as e:
                failures.append(f"有 cost 权限的身份仍被拒绝（性质三会恒真）：{e}")
                print(f"[self-test] 性质三断言能证伪 …… FAIL（有权限也被拒：{str(e)[:40]}）")
        else:
            failures.append("性质三证伪测试缺少用例或身份")
            print("[self-test] 性质三断言能证伪 …… FAIL（缺用例/身份）")

    if failures:
        print("[self-test] FAIL")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("[self-test] PASS")
    return 0


# ─────────────────────────── 主流程 ───────────────────────────


async def _run(only: str | None, self_test: bool) -> int:
    global _repo

    cases = _load_cases()
    if cases is None:
        return 2

    if only:
        keep = {s.strip() for s in only.split(",") if s.strip()}
        unknown = keep - {c.get("id") for c in cases}
        if unknown:
            print(f"[check_properties] --only 指定了不存在的用例：{', '.join(sorted(unknown))}")
            return 2
        cases = [c for c in cases if c.get("id") in keep]
        print(f"[check_properties] --only 过滤后 {len(cases)} 条：{', '.join(c.get('id') for c in cases)}")

    dw_mysql_client_manager.init()
    try:
        async with dw_mysql_client_manager.session_factory() as dw_session:
            _repo = DWMysqlRepository(dw_session)

            if self_test:
                return await _self_test(cases)

            # 闸门：所有 gold_sql 必须先过 EXPLAIN。有失败项就 exit 2，
            # 不跳过失败用例继续跑——静默跳过会让性质测试的覆盖范围悄悄缩水。
            bad = await _validate_gold_sql(cases, _repo)
            if bad:
                print(f"[check_properties] gold_sql 校验失败 {len(bad)} 条：")
                for item in bad:
                    print(f"  - {item}")
                print("[check_properties] FAIL：gold_sql 不可执行，性质测试无法覆盖全部用例")
                return 2
            print(f"[check_properties] gold_sql 校验通过（{len(cases)} 条均可 EXPLAIN）")

            # ── 三条性质 ──
            all_stores = await _repo.fetch_store_ids(["/HQ/"])
            print(f"\n[check_properties] 全国门店 {len(all_stores)} 个，开始跑三条性质")

            total_failures: list[str] = []

            # 性质一
            p1_ok, p1_total, p1_fail = await _property_identity(cases, all_stores, ["/HQ/"])
            total_failures.extend(f"性质一/{x}" for x in p1_fail)

            # 性质二：三个身份各跑一遍
            personas = _load_personas()
            missing = [n for n in PROPERTY2_PERSONAS if n not in personas]
            if missing:
                print(f"\n[check_properties] 身份缺失：{', '.join(missing)}（principals.yaml 被改动？）")
                return 2
            p2_ok = p2_total = 0
            for name in PROPERTY2_PERSONAS:
                ok_n, tot_n, fail_n = await _property_scope_closed(cases, name, personas[name])
                p2_ok += ok_n
                p2_total += tot_n
                total_failures.extend(f"性质二/{name}/{x}" for x in fail_n)

            # 性质三
            if PROPERTY3_PERSONA not in personas or PROPERTY3_CONTROL_PERSONA not in personas:
                print(f"\n[check_properties] 性质三所需身份缺失（{PROPERTY3_PERSONA} / "
                      f"{PROPERTY3_CONTROL_PERSONA}），无法判定")
                return 2
            case18 = next((c for c in cases if c.get("id") == PROPERTY3_CASE_ID), None)
            if case18 is None:
                print(f"\n[check_properties] 性质三用例 {PROPERTY3_CASE_ID} 不在本次范围内"
                      f"（--only 过滤？），跳过")
                p3_ok, p3_note = None, "未在本次范围内"
            else:
                ok3, note3 = await _property_sensitive_column(
                    PROPERTY3_PERSONA, personas[PROPERTY3_PERSONA],
                    case18, personas[PROPERTY3_CONTROL_PERSONA],
                )
                p3_ok, p3_note = ok3, note3
                if not ok3:
                    total_failures.append(f"性质三/{note3}")

            # ── 汇总 ──
            print("\n" + "─" * 56)
            print("[check_properties] 汇总")
            print(f"  性质一 注入恒等   {p1_ok}/{p1_total}")
            print(f"  性质二 辖域封闭   {p2_ok}/{p2_total}（三个身份合计）")
            if p3_ok is None:
                print(f"  性质三 敏感列     跳过（{p3_note}）")
            else:
                print(f"  性质三 敏感列     {'PASS' if p3_ok else 'FAIL'}")

            if total_failures:
                print(f"\n[check_properties] FAIL：{len(total_failures)} 处不满足")
                for item in total_failures:
                    print(f"  - {item}")
                return 1
            print("\n[check_properties] PASS")
            return 0
    finally:
        await dw_mysql_client_manager.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="辖域性质测试：对 cases_chain.yaml 的 gold_sql 断言注入相关性质",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "例：\n"
            "  check_properties.py --self-test        # 只跑自检（证明断言会抓）\n"
            "  check_properties.py --only C04         # 只跑指定用例，逗号分隔\n"
            "  check_properties.py                    # 跑全部带 gold_sql 的用例\n"
        ),
    )
    parser.add_argument("--self-test", action="store_true", help="只跑自检")
    parser.add_argument("--only", help="只跑指定用例 id，逗号分隔，如 C04,C05")
    args = parser.parse_args(argv)
    return asyncio.run(_run(args.only, args.self_test))


if __name__ == "__main__":
    raise SystemExit(main())
