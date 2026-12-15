"""grain.yaml 与 dw 实际结构的对账测试。

要证明的事：`conf/grain.yaml` 里声明的唯一键，与数据库里真实存在的唯一索引
**逐表一致**。这份声明是 fanout_guard 的唯一依据——声明漂移了，
扇出检测就会静默失效（漏报比误报更危险：它给的是全量数据，看起来却正常）。

两条用例各守一侧：
- `test_unique_matches_db`：声明的内容（unique）要与 DB 相符
- `test_all_dw_tables_declared`：声明的范围（表）要覆盖 DB 全部表，
  漏表等于"这张表的 JOIN 永远放行"
"""

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent.fanout_guard import GRAIN_PATH, load_grain  # noqa: E402
from app.conf.app_config import app_config  # noqa: E402

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402


def _db_url() -> str:
    cfg = app_config.db_dw
    return (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )


async def _fetch_unique_keys() -> dict[str, set[str]]:
    """从 information_schema.statistics 读 non_unique=0 的索引，按表聚合。

    单列唯一索引聚合后就是 {col}；复合唯一键（含 PRIMARY）聚合后是多元素集合。
    一张表可能有多个唯一索引（如 PK + uk_xxx），故取并集。
    """
    engine = create_async_engine(_db_url(), pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT table_name, index_name, "
                    "GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols "
                    "FROM information_schema.statistics "
                    "WHERE table_schema = :db AND non_unique = 0 "
                    "GROUP BY table_name, index_name"
                ),
                {"db": app_config.db_dw.database},
            )
            keys: dict[str, set[str]] = {}
            for table_name, _index_name, cols in result.fetchall():
                members = {c.strip().lower() for c in str(cols).split(",") if c.strip()}
                keys.setdefault(str(table_name).lower(), set()).update(members)
            return keys
    finally:
        await engine.dispose()


async def _fetch_base_tables() -> set[str]:
    engine = create_async_engine(_db_url(), pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = :db AND table_type = 'BASE TABLE'"
                ),
                {"db": app_config.db_dw.database},
            )
            return {str(row[0]).lower() for row in result.fetchall()}
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def grain() -> dict[str, dict]:
    assert GRAIN_PATH.is_file(), f"conf/grain.yaml 不存在：{GRAIN_PATH}"
    load_grain.cache_clear()
    return load_grain()


def test_unique_matches_db(grain: dict[str, dict]) -> None:
    """声明的 unique 必须与 DB 的实际唯一键逐表相符。

    比对方向是「双向」的：声明缺列、声明多列都要报——
    只查一个方向的话，声明写宽了（把非唯一列当唯一）会漏掉，
    而那正是最危险的方向（会放行真正的扇出）。
    """
    db_keys = asyncio.run(_fetch_unique_keys())
    assert db_keys, "未能从 information_schema 读到任何唯一键，检查 dw 连接"

    mismatches = []
    for table, spec in sorted(grain.items()):
        declared = set(spec["unique"])
        actual = db_keys.get(table)
        if actual is None:
            mismatches.append(f"{table}: 库中不存在该表（声明里却有一行）")
            continue
        if declared != actual:
            only_declared = sorted(declared - actual)
            only_db = sorted(actual - declared)
            detail = []
            if only_declared:
                detail.append(f"声明多出 {only_declared}")
            if only_db:
                detail.append(f"声明缺少 {only_db}")
            mismatches.append(
                f"{table}: 声明 {sorted(declared)} vs 实际 {sorted(actual)}（"
                + "；".join(detail)
                + "）"
            )

    assert not mismatches, (
        "grain.yaml 的 unique 与 dw 实际唯一键不符：\n  " + "\n  ".join(mismatches)
    )


def test_all_dw_tables_declared(grain: dict[str, dict]) -> None:
    """dw 的每张基础表都必须在 grain.yaml 里有声明。

    漏一张的后果不是"报错"，而是"该表参与的任何 JOIN 都被静默放行"——
    fanout_guard 对未声明的右表会报警，但**左表**漏声明不影响判定，
    所以真正危险的是「新增表没人声明、它自己作为左表被放大」这种情形。
    """
    db_tables = asyncio.run(_fetch_base_tables())
    assert db_tables, "未能从 information_schema 读到任何表，检查 dw 连接"

    missing = sorted(db_tables - set(grain))
    extra = sorted(set(grain) - db_tables)

    problems = []
    if missing:
        problems.append(f"dw 中存在但 grain.yaml 未声明：{missing}")
    if extra:
        problems.append(f"grain.yaml 声明了但 dw 中不存在：{extra}")

    assert not problems, "\n".join(problems)
