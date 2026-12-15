#!/usr/bin/env python
"""会话认领：把无主会话（owner_id IS NULL）归给指定用户

两种用法：

    # 单个认领（无主 → 认领）
    uv run python scripts/claim_conversations.py \
        --thread <thread_id> --user u-admin --as u-ops

    # 单个转移（已归属 → 改归属，必须声明当前归属）
    uv run python scripts/claim_conversations.py \
        --thread <thread_id> --user u-admin --as u-ops --expect-owner u-store-b

    # 批量：所有无主会话归给某用户
    uv run python scripts/claim_conversations.py --all-null-to u-admin --as u-ops --dry-run
    uv run python scripts/claim_conversations.py --all-null-to u-admin --as u-ops

为什么需要这个脚本：

M1b-3 起会话按 owner_id 做归属校验，且「首次写入才认领」——不自动认领
已有的 NULL 会话（那等于允许任何知道 thread_id 的人抢占）。所以 33 条
历史会话在迁移后对所有非 hq 角色不可见。要恢复可见性，必须由运维
明确执行认领：谁该拥有哪条会话，是有业务含义的决定，不能由程序猜。

五条硬约束：
1. **只改 owner_id**，不动 title / created_at / updated_at / 任何轮次。
   写 SQL 时只 SET 一列，避免 ORM 的 onupdate 把 updated_at 顺手刷新——
   认领是管理动作，不该让会话在列表里"刚刚活跃"。
2. **改归属必须声明当前归属**（--expect-owner），不做「无条件覆盖」。
   早期的「强制覆盖」开关问题在于：调用方只要记得加它，就能把任何人的会话
   改走，且事后无法区分"我以为它是无主的"和"我知道它属于别人"。
   --expect-owner 强制调用方先读到实际值再写进去，写错就中止——
   这等价于一次乐观锁，把"意图"变成可校验的断言。
   批量模式不给 --expect-owner：它只碰 owner_id IS NULL 的行，
   "全是 NULL"本身就是前置条件。
3. **--as 必填**：认领是管理操作，审计记录必须有执行主体。留空等于
   丢弃"谁做的"，而那正是这类操作唯一的追责线索。
4. **--dry-run 必须能看到完整清单**：不止统计数字，要逐条打印 thread_id，
   否则无法核对"这 33 条是不是我以为的那 33 条"。
5. **绝不创建会话**。只用 UPDATE，影响行数为 0 就是没这条会话，报错而非 INSERT。

退出码：0 成功（含无操作）；1 执行失败；2 参数或前置条件错误。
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
from app.core.audit import audit  # noqa: E402

TABLE = "conversation"


def _fmt_owner(owner: str | None) -> str:
    """把 owner_id 渲染成人能读的形式（NULL 不打印成字符串 "None"）。"""
    return owner if owner is not None else "无主（NULL）"


def _engine():
    """构造 chat 库的异步引擎（与仓储层同一套配置）。"""
    cfg = app_config.db_chat
    url = (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )
    return create_async_engine(url, pool_pre_ping=True)


async def _get_owner(conn, thread_id: str):
    """返回 (存在?, owner_id)。存在但 owner 为 None 表示无主。"""
    row = (
        await conn.execute(
            text(f"SELECT owner_id FROM {TABLE} WHERE thread_id = :t"),
            {"t": thread_id},
        )
    ).first()
    if row is None:
        return False, None
    return True, row[0]


async def _list_null_threads(conn) -> list[str]:
    """列出全部无主会话的 thread_id（按 thread_id 排序，便于核对）。"""
    rows = (
        await conn.execute(
            text(f"SELECT thread_id FROM {TABLE} WHERE owner_id IS NULL ORDER BY thread_id")
        )
    ).scalars().all()
    return list(rows)


async def _claim_one(conn, thread_id: str, user: str) -> int:
    """把一条无主会话归给用户。返回受影响行数。

    只用 UPDATE 且只 SET owner_id：
    - 不碰 title / 时间戳，认领不改变会话内容与活跃时间
    - 条件里带 `owner_id IS NULL`，即使并发被别的进程认领也不会抢过来
      （这层保护与外面的检查重复，但并发下外面的检查会过期）
    """
    result = await conn.execute(
        text(f"UPDATE {TABLE} SET owner_id = :u WHERE thread_id = :t AND owner_id IS NULL"),
        {"u": user, "t": thread_id},
    )
    return result.rowcount or 0


async def _transfer_one(conn, thread_id: str, user: str, expected: str) -> int:
    """把一条已归属会话改归给用户。返回受影响行数。

    与 _claim_one 的区别是**不带** `owner_id IS NULL`，而带
    `owner_id = :expected`：调用方已经声明了它读到的归属，就把这个断言写进
    WHERE 里。并发下若别人先改了归属，这里同样命中 0 行而失败——不会出现
    "读到 A、写掉 B" 的窗口。
    """
    result = await conn.execute(
        text(
            f"UPDATE {TABLE} SET owner_id = :u "
            f"WHERE thread_id = :t AND owner_id = :expected"
        ),
        {"u": user, "t": thread_id, "expected": expected},
    )
    return result.rowcount or 0


def _audit_claim(
    *,
    as_user: str,
    thread_id: str,
    new_owner: str,
    old_owner: str | None,
) -> None:
    """认领成功后写一条审计（outcome="claim"）。

    role 固定 "hq"：系统里没有 admin 角色，认领是只有 hq 能做的管理动作。
    store_count=0 / sql=None：认领既不查数也不执行业务 SQL，这两个字段
    对管理动作没有意义，但 schema 要求必填。
    thread_owner 记**变更后**的归属，previous_owner 记**变更前**的——
    两者相同即为无操作，不同才是真正的转移。
    """
    audit(
        user_id=as_user,
        role="hq",
        store_count=0,
        sql=None,
        outcome="claim",
        thread_id=thread_id,
        thread_owner=new_owner,
        previous_owner=old_owner,
    )


async def claim_single(
    user: str,
    thread_id: str,
    expect_owner: str | None,
    dry_run: bool,
    as_user: str,
) -> int:
    """单条认领 / 转移。返回退出码。"""
    engine = _engine()
    try:
        async with engine.begin() as conn:
            exists, current = await _get_owner(conn, thread_id)
            if not exists:
                # 不建会话：认领只对已存在的会话有意义
                print(f"错误：会话不存在：{thread_id}")
                print("  本脚本只更新已存在的会话，不会新建。请确认 thread_id 是否正确。")
                return 2

            # 分支一：调用方声明了当前归属 → 校验断言
            if expect_owner is not None:
                if current != expect_owner:
                    print(
                        f"错误：当前归属为 {_fmt_owner(current)}，"
                        f"与 --expect-owner {expect_owner} 不符。"
                    )
                    print(
                        "  这通常说明：会话已被别人改走，或你记错了归属。"
                        "本脚本不会盲目覆盖，请先用 --dry-run 核对实际值。"
                    )
                    return 2
                print(f"[转移] {thread_id} 当前归属 {current} → 将改为 {user}")
                mode = "transfer"
            # 分支二：没声明 → 只允许认领无主的
            elif current is not None:
                print(f"错误：该会话已归属 {current}，不能重复认领。")
                print(f"  如需改归属，加 --expect-owner {current}")
                return 2
            else:
                print(f"[待认领] {thread_id}（当前无主）→ {user}")
                mode = "claim"

            if dry_run:
                print()
                print("[dry-run] 未执行任何 UPDATE，也未写审计。去掉 --dry-run 才会真正写入。")
                return 0

            if mode == "transfer":
                affected = await _transfer_one(conn, thread_id, user, expect_owner)
            else:
                affected = await _claim_one(conn, thread_id, user)

            if affected == 0:
                # 条件未命中：多半是并发下别人先改了
                print(f"[跳过] {thread_id} 未能更新（可能已被其他进程改动）")
                return 1

            _audit_claim(
                as_user=as_user,
                thread_id=thread_id,
                new_owner=user,
                old_owner=current,
            )

            print(f"[认领] {thread_id} → {user}（执行者 {as_user}）")
            print()
            print("[汇总] 认领 1 条 / 跳过 0 条")
            return 0
    finally:
        await engine.dispose()


async def claim_all_null(user: str, dry_run: bool, as_user: str) -> int:
    """批量认领所有无主会话。只碰 owner_id IS NULL，不支持改归属。"""
    engine = _engine()
    try:
        async with engine.begin() as conn:
            threads = await _list_null_threads(conn)

            if not threads:
                print("[结果] 没有无主会话，无需认领。")
                print()
                print("[汇总] 认领 0 条 / 跳过 0 条")
                return 0

            print(f"[待认领] 共 {len(threads)} 条无主会话 → {user}（执行者 {as_user}）")
            for tid in threads:
                print(f"  {tid}")

            if dry_run:
                print()
                print(f"[dry-run] 未执行任何 UPDATE，也未写审计。实际会认领 {len(threads)} 条。")
                print("[汇总] 认领 0 条 / 跳过 0 条（dry-run 不产生变更）")
                return 0

            print()
            claimed = 0
            skipped = 0
            for tid in threads:
                affected = await _claim_one(conn, tid, user)
                if affected:
                    claimed += 1
                    # 批量只碰 NULL 行，previous_owner 恒为 None
                    _audit_claim(as_user=as_user, thread_id=tid, new_owner=user, old_owner=None)
                    print(f"[认领] {tid} → {user}")
                else:
                    skipped += 1
                    print(f"[跳过] {tid}（已被其他进程认领）")

            print()
            print(f"[汇总] 认领 {claimed} 条 / 跳过 {skipped} 条")
            return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="把无主会话（owner_id IS NULL）归给指定用户；只改 owner_id，不新建会话"
    )
    # --user 必填性随模式变化：单条模式必须知道归属人；批量模式的归属人
    # 已由 --all-null-to 给出，--user 可省（两者同时给出时仍须一致）。
    parser.add_argument("--user", help="归属用户 ID（如 u-admin）")

    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--thread", help="单条：指定 thread_id")
    target.add_argument(
        "--all-null-to",
        metavar="USER",
        help="批量：所有无主会话归给该用户（须与 --user 一致）",
    )

    parser.add_argument(
        "--expect-owner",
        metavar="USER",
        help=(
            "仅对 --thread 生效：声明该会话当前的归属。"
            "实际归属与它不符则中止；给出后可转移已归属的会话"
        ),
    )
    parser.add_argument(
        "--as",
        dest="as_user",
        required=True,
        metavar="USER",
        help="执行者用户 ID（写入审计，管理操作必须留主体）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将要认领的 thread_id，不执行 UPDATE、不写审计",
    )
    args = parser.parse_args(argv)

    # --thread 是单条模式，归属人只能来自 --user，缺了就无法确定归给谁。
    if args.thread is not None and not args.user:
        parser.error("--thread 模式必须给 --user")

    # --all-null-to 带了自己的用户名参数，与 --user 重复；两者必须一致，
    # 否则调用方以为自己指定了 A，实际归给了 B。
    if args.all_null_to is not None:
        if args.user is not None and args.all_null_to != args.user:
            print(
                f"错误：--all-null-to {args.all_null_to} 与 --user {args.user} 不一致。\n"
                "  两者都表示归属用户，请写成同一个值（--all-null-to 的值仅用于语义清晰）。"
            )
            return 2
        if args.expect_owner is not None:
            print(
                "错误：--expect-owner 只能与 --thread 一起用。\n"
                "  批量模式只碰 owner_id IS NULL 的会话，「全是 NULL」本身就是前置条件。"
            )
            return 2
        # 批量模式未给 --user 时，归属人取 --all-null-to 的值。
        return asyncio.run(
            claim_all_null(args.all_null_to, args.dry_run, args.as_user)
        )

    return asyncio.run(
        claim_single(args.user, args.thread, args.expect_owner, args.dry_run, args.as_user)
    )


if __name__ == "__main__":
    raise SystemExit(main())
