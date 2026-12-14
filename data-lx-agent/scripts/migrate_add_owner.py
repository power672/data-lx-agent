"""chat 库表结构迁移：conversation 增加 owner_id 与 org_path_snapshot

**本脚本是 chat 库表结构的唯一记录。**
仓库内没有独立的 DDL 文件（无 schema.sql / migrations 目录），
history 也不保证可回放。因此：任何对 chat 库的表结构改动，
都必须写进本脚本（或同目录的新脚本），否则下一次重建库无从得知。

本次改动（session-ownership，M1b-3）：
  + conversation.owner_id          VARCHAR(64)  NULL  —— 归属用户，NULL 表示无主
  + conversation.org_path_snapshot VARCHAR(200) NULL  —— 创建时辖域快照，审计用
  + INDEX idx_owner (owner_id)                        —— 列表按 owner 过滤

设计取舍：
- 两列均允许 NULL，故 ALTER 在 MySQL 8 上是 INSTANT DDL，不重建表、不锁写
- 两列分开执行：幂等判断是逐列的，可能只有一个已存在（半途中断后的重跑）
- 索引单独判断，查 information_schema.statistics
- 全程无 UPDATE / DELETE，不触碰任何数据；历史 33 个会话的 owner_id 保持 NULL

用法：
    uv run python scripts/migrate_add_owner.py --dry-run   # 只看将执行的 DDL
    uv run python scripts/migrate_add_owner.py             # 真正执行（等同 --up）
    uv run python scripts/migrate_add_owner.py             # 再跑一次：全部「已存在，跳过」

回退（4.1）：
    uv run python scripts/migrate_add_owner.py --down --dry-run   # 只看将删除什么
    uv run python scripts/migrate_add_owner.py --down             # 真正回退
    uv run python scripts/migrate_add_owner.py --down             # 再跑一次：全部「不存在，跳过」

回退顺序固定为**逆序**：DROP INDEX idx_owner → DROP COLUMN org_path_snapshot
→ DROP COLUMN owner_id。顺序不可调换：idx_owner 建在 owner_id 上，
先删列会被 MySQL 以「Cannot drop column needed in an index」拒绝。
每步独立判断存在性，因此半途中断后重跑不会报错，也不会误删别的对象。

`--up` 与 `--down` 互斥，同时给出直接报错退出（退出码 2）——
一次只做一件事，混在一起容易在慌乱中把库改成第三种状态。

幂等：列或索引已存在（回退时：已不存在）则跳过并打印，不报错。
"""

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.conf.app_config import app_config  # noqa: E402

TABLE = "conversation"

# 按执行顺序：两列各自一条 DDL，索引单独一条
COLUMNS = [
    {
        "name": "owner_id",
        "ddl": f"ALTER TABLE {TABLE} ADD COLUMN owner_id VARCHAR(64) NULL",
        "desc": "归属用户，NULL 表示无主",
    },
    {
        "name": "org_path_snapshot",
        "ddl": f"ALTER TABLE {TABLE} ADD COLUMN org_path_snapshot VARCHAR(200) NULL",
        "desc": "创建时辖域快照",
    },
]

INDEX = {
    "name": "idx_owner",
    "ddl": f"ALTER TABLE {TABLE} ADD INDEX idx_owner (owner_id)",
    "desc": "列表按 owner 过滤",
}

# 回退 DDL：顺序是 COLUMNS 与 INDEX 的严格逆序。
# 不在常量里绑定检查函数（那会带来定义顺序耦合），由 rollback() 按 kind 分派。
DOWN_STEPS = [
    {
        "kind": "索引",
        "name": INDEX["name"],
        "ddl": f"ALTER TABLE {TABLE} DROP INDEX idx_owner",
        "desc": "先删索引：它依赖 owner_id，先删列会被 MySQL 拒绝",
    },
    {
        "kind": "列",
        "name": "org_path_snapshot",
        "ddl": f"ALTER TABLE {TABLE} DROP COLUMN org_path_snapshot",
        "desc": "创建时辖域快照",
    },
    {
        "kind": "列",
        "name": "owner_id",
        "ddl": f"ALTER TABLE {TABLE} DROP COLUMN owner_id",
        "desc": "归属用户",
    },
]


def _engine():
    """构造 chat 库的异步引擎（与仓储层同一套配置）。"""
    cfg = app_config.db_chat
    url = (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )
    return create_async_engine(url, pool_pre_ping=True)


async def _column_exists(conn, name: str) -> bool:
    sql = text(
        "SELECT COUNT(*) FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = :t AND column_name = :c"
    )
    return int((await conn.execute(sql, {"t": TABLE, "c": name})).scalar_one()) > 0


async def _index_exists(conn, name: str) -> bool:
    sql = text(
        "SELECT COUNT(*) FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = :t AND index_name = :i"
    )
    return int((await conn.execute(sql, {"t": TABLE, "i": name})).scalar_one()) > 0


async def _list_columns(conn) -> list[str]:
    sql = text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = :t ORDER BY ordinal_position"
    )
    rows = (await conn.execute(sql, {"t": TABLE})).scalars().all()
    return list(rows)


async def migrate(dry_run: bool = False) -> int:
    """执行迁移。返回 0 表示成功（含「全部已存在」），非 0 表示失败。"""
    engine = _engine()
    try:
        async with engine.begin() as conn:
            before = await _list_columns(conn)
            print(f"[迁移前] {TABLE} 共 {len(before)} 列：{', '.join(before)}")
            print()

            pending: list[tuple[str, str, str]] = []
            for col in COLUMNS:
                if await _column_exists(conn, col["name"]):
                    print(f"  列 {col['name']:<18} 已存在，跳过")
                else:
                    pending.append(("列", col["name"], col["ddl"]))
                    print(f"  列 {col['name']:<18} 不存在 → 待新增（{col['desc']}）")

            if await _index_exists(conn, INDEX["name"]):
                print(f"  索引 {INDEX['name']:<16} 已存在，跳过")
            else:
                # 索引依赖 owner_id，若列也要新增，索引排在列之后
                pending.append(("索引", INDEX["name"], INDEX["ddl"]))
                print(f"  索引 {INDEX['name']:<16} 不存在 → 待新增（{INDEX['desc']}）")
            print()

            if not pending:
                print("[结果] 全部已存在，无需变更。")
                after = await _list_columns(conn)
                print(f"[迁移后] {TABLE} 共 {len(after)} 列：{', '.join(after)}")
                return 0

            print(f"[计划] 待执行 {len(pending)} 条 DDL：")
            for kind, name, ddl in pending:
                print(f"  -- {kind} {name}")
                print(f"  {ddl};")
            print()

            if dry_run:
                print("[dry-run] 未执行任何 DDL。去掉 --dry-run 才会真正写入。")
                return 0

            for kind, name, ddl in pending:
                print(f"[执行] {kind} {name} ...", end=" ", flush=True)
                await conn.execute(text(ddl))
                print("OK")

            after = await _list_columns(conn)
            print()
            print(f"[迁移后] {TABLE} 共 {len(after)} 列：{', '.join(after)}")
            added = [c for c in after if c not in before]
            print(f"[新增] {', '.join(added) if added else '无'}")
            return 0
    finally:
        await engine.dispose()


async def rollback(dry_run: bool = False) -> int:
    """回退迁移：按 DOWN_STEPS 逆序删除索引与两列。返回 0 表示成功。

    每一步都先查「它还在吗」：不在就跳过并打印。
    这样半途中断（比如删完索引、删列时连接断了）之后重跑，
    已完成的步骤会安静跳过，不会因为"DROP 一个不存在的东西"而报错中断。

    只删结构，不碰数据：DROP COLUMN 会连带丢弃该列的值，
    但这里删除的两列都是本变更新增的（历史数据全为 NULL），
    所以不存在"删掉业务数据"的风险。conversation 的行数在任何一步都不应变化。
    """
    engine = _engine()
    try:
        async with engine.begin() as conn:
            before = await _list_columns(conn)
            print(f"[回退前] {TABLE} 共 {len(before)} 列：{', '.join(before)}")
            print()

            pending: list[tuple[str, str, str]] = []
            for step in DOWN_STEPS:
                if step["kind"] == "索引":
                    exists = await _index_exists(conn, step["name"])
                else:
                    exists = await _column_exists(conn, step["name"])

                if exists:
                    pending.append((step["kind"], step["name"], step["ddl"]))
                    print(f"  {step['kind']} {step['name']:<18} 存在 → 待删除（{step['desc']}）")
                else:
                    print(f"  {step['kind']} {step['name']:<18} 不存在，跳过")
            print()

            if not pending:
                print("[结果] 无需回退，目标结构已达成。")
                after = await _list_columns(conn)
                print(f"[回退后] {TABLE} 共 {len(after)} 列：{', '.join(after)}")
                return 0

            print(f"[计划] 待执行 {len(pending)} 条 DDL（逆序）：")
            for kind, name, ddl in pending:
                print(f"  -- {kind} {name}")
                print(f"  {ddl};")
            print()

            if dry_run:
                print("[dry-run] 未执行任何 DDL。去掉 --dry-run 才会真正删除。")
                return 0

            for kind, name, ddl in pending:
                print(f"[执行] {kind} {name} ...", end=" ", flush=True)
                await conn.execute(text(ddl))
                print("OK")

            after = await _list_columns(conn)
            print()
            print(f"[回退后] {TABLE} 共 {len(after)} 列：{', '.join(after)}")
            dropped = [c for c in before if c not in after]
            print(f"[已删] {', '.join(dropped) if dropped else '无'}")
            return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="chat.conversation 增删 owner_id / org_path_snapshot 与 idx_owner（幂等）"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将要执行的 DDL，不执行",
    )
    # 用 mutually_exclusive_group：--up 与 --down 同时给出时 argparse 直接
    # 报错退出（退出码 2），不用自己写 if 判断，也不会出现"两个都执行"。
    direction = parser.add_mutually_exclusive_group()
    direction.add_argument(
        "--up",
        action="store_true",
        help="正向迁移（默认行为，可省略）",
    )
    direction.add_argument(
        "--down",
        action="store_true",
        help="回退：逆序删除 idx_owner 与两列（幂等）",
    )
    args = parser.parse_args(argv)

    if args.down:
        return asyncio.run(rollback(dry_run=args.dry_run))
    # 未给 --down 即正向；--up 只是显式声明，行为与省略时相同
    return asyncio.run(migrate(dry_run=args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
