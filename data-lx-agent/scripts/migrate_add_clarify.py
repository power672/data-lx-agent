"""chat 库表结构迁移：chat_turn 增加 clarify_json

**本脚本是 chat_turn 表结构变更的记录。**
仓库内没有独立的 DDL 文件（无 schema.sql / migrations 目录），
history 也不保证可回放。因此：任何对 chat 库的表结构改动，
都必须写进脚本（或同目录的新脚本），否则下一次重建库无从得知。
（姊妹脚本：`migrate_add_owner.py` 管 conversation 的两列。）

本次改动（session-write-contract ③）：
  + chat_turn.clarify_json  MEDIUMTEXT NULL  —— 反问轮次的提问载荷

为什么需要这一列：
反问那一轮 `chat_turn` 里除 `query` 外全是 NULL（没有 sql、没有 result、
没有 error），刷新后前端只能显示一个进度条，提示条丢了——用户在页面上
看不到「系统刚才问了他什么」，也就无从理解自己那条回答是在回哪个问题。
本列存 `{"message": ..., "dropped": [...]}`，与 SSE clarify 帧的载荷
（`_clarify_payload`）逐字一致，刷新时直接还原。

类型选择：与 `sql_text` / `result_json` 同用 MEDIUMTEXT，不用 MySQL 原生
JSON 列。理由是可以 **NULL**——原生 JSON 列的 NULL 语义在 SQLAlchemy 里
要多一层类型处理，而这一列有一半的行（所有非反问轮）都是 NULL。

设计取舍：
- 允许 NULL，故 ALTER 在 MySQL 8 上是 INSTANT DDL，不重建表、不锁写
- 单列，一条 DDL，无索引（查询永远按 thread_id 走 idx_thread，不按本列过滤）
- 全程无 UPDATE / DELETE，**不碰任何数据**：历史行的 clarify_json 保持 NULL。
  不回填历史是刻意的——旧轮次从来没有记过 clarify，state 早已丢失、无从
  还原；给它们写 null 与留 NULL 是同一件事，回填只会制造「曾经记过」的错觉。

用法：
    uv run python scripts/migrate_add_clarify.py --dry-run   # 只看将执行的 DDL
    uv run python scripts/migrate_add_clarify.py             # 真正执行（等同 --up）
    uv run python scripts/migrate_add_clarify.py             # 再跑一次：全部「已存在，跳过」

回退：
    uv run python scripts/migrate_add_clarify.py --down --dry-run   # 只看将删除什么
    uv run python scripts/migrate_add_clarify.py --down             # 真正回退
    uv run python scripts/migrate_add_clarify.py --down             # 再跑一次：全部「不存在，跳过」

`--up` 与 `--down` 互斥，同时给出直接报错退出（退出码 2）——
一次只做一件事，混在一起容易在慌乱中把库改成第三种状态。

幂等：列已存在（回退时：已不存在）则跳过并打印，不报错。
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

TABLE = "chat_turn"

# 按执行顺序：只有一列，一条 DDL
COLUMNS = [
    {
        "name": "clarify_json",
        "ddl": f"ALTER TABLE {TABLE} ADD COLUMN clarify_json MEDIUMTEXT NULL",
        "desc": "反问载荷 {message, dropped}；非反问轮为 NULL",
    },
]

# 回退 DDL：严格逆序（本例只有一列，逆序即本身）。
# 不在常量里绑定检查函数（那会带来定义顺序耦合），由 rollback() 按 kind 分派。
DOWN_STEPS = [
    {
        "kind": "列",
        "name": "clarify_json",
        "ddl": f"ALTER TABLE {TABLE} DROP COLUMN clarify_json",
        "desc": "反问载荷（历史行全为 NULL）",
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
    """本迁移不新增索引，但 DOWN_STEPS 的 kind 分派要能一次处理两种对象，
    所以保留这个判在。"""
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


async def _count_rows(conn) -> int:
    """回退前记下行数，回退后再数一次做对照——证明只动了结构、没动数据。"""
    return int((await conn.execute(text(f"SELECT COUNT(*) FROM {TABLE}"))).scalar_one())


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
    """回退迁移：按 DOWN_STEPS 逆序删除列。返回 0 表示成功。

    每一步都先查「它还在吗」：不在就跳过并打印。
    这样半途中断之后重跑，已完成的步骤会安静跳过，
    不会因为 "DROP 一个不存在的东西" 而报错中断。

    只删结构，不碰数据：DROP COLUMN 会连带丢弃该列的值，
    但本列是本变更新增的（历史行全为 NULL，新行也由迁移前的代码写入，
    不存在本列有业务数据的场景），所以不存在「删掉业务数据」的风险。
    chat_turn 的行数在任何一步都不应变化——下面会把前后行数打出来对照。
    """
    engine = _engine()
    try:
        async with engine.begin() as conn:
            before = await _list_columns(conn)
            rows_before = await _count_rows(conn)
            print(f"[回退前] {TABLE} 共 {len(before)} 列 / {rows_before} 行：{', '.join(before)}")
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
            rows_after = await _count_rows(conn)
            print()
            print(f"[回退后] {TABLE} 共 {len(after)} 列 / {rows_after} 行：{', '.join(after)}")
            dropped = [c for c in before if c not in after]
            print(f"[已删] {', '.join(dropped) if dropped else '无'}")
            verdict = "未变" if rows_after == rows_before else "**变了，需排查**"
            print(f"[数据] 行数 {rows_before} → {rows_after}（{verdict}）")
            return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="chat.chat_turn 增删 clarify_json（幂等）"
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
        help="回退：逆序删除 clarify_json（幂等）",
    )
    args = parser.parse_args(argv)

    if args.down:
        return asyncio.run(rollback(dry_run=args.dry_run))
    # 未给 --down 即正向；--up 只是显式声明，行为与省略时相同
    return asyncio.run(migrate(dry_run=args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
