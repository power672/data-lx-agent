"""迁移脚本：为 meta.metric_info 补齐 B3 的 7 个扩展列，并回填旧行

幂等：按 information_schema 判断缺失列，只补缺的；回填只针对 NULL 行。
重复执行应输出「新增 0 列，7 列已存在，回填 0 行」。

禁止 DROP TABLE（会丢旧指标行），禁止修改既有列的类型与可空性。
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# 列定义：顺序与 design.md §1 一致
COLUMNS: list[tuple[str, str]] = [
    ("formula", "varchar(500) NULL COMMENT '口径公式（可执行 SQL 片段）'"),
    ("unit", "varchar(20) NULL COMMENT '单位：元/单/人/件/%/天'"),
    ("enabled", "tinyint NOT NULL DEFAULT 1 COMMENT '1 启用 / 0 停用'"),
    ("version", "int NOT NULL DEFAULT 1 COMMENT '口径版本，改口径 +1'"),
    ("effective_from", "date NULL COMMENT '生效日期'"),
    ("visible_roles", "varchar(200) NULL COMMENT '可见角色，逗号分隔；NULL=全部可见'"),
    ("disabled_reason", "varchar(200) NULL COMMENT '停用原因（缺什么数据）'"),
]


async def main() -> None:
    cfg = app_config.db_meta
    url = (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.begin() as conn:
            result = await conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :db AND table_name = 'metric_info'"
                ),
                {"db": cfg.database},
            )
            existing = {row[0] for row in result.fetchall()}
            pre_existing = [name for name, _ in COLUMNS if name in existing]
            print(f"[migrate] 迁移前 {cfg.database}.metric_info 共 {len(existing)} 列")

            added: list[str] = []
            for name, definition in COLUMNS:
                if name in existing:
                    continue
                await conn.execute(
                    text(f"ALTER TABLE metric_info ADD COLUMN {name} {definition}")
                )
                added.append(name)
                print(f"[migrate] 已新增列：{name}")

            missing = [
                name for name, _ in COLUMNS
                if name not in existing and name not in added
            ]

            result = await conn.execute(
                text(
                    "UPDATE metric_info SET enabled = 1, version = 1 "
                    "WHERE enabled IS NULL OR version IS NULL"
                )
            )
            backfilled = result.rowcount or 0

            result = await conn.execute(text("SELECT COUNT(*) FROM metric_info"))
            total = result.scalar_one()

            print(f"[migrate] 新增 {len(added)} 列：{', '.join(added) if added else '无'}")
            print(
                f"[migrate] 迁移前已存在 {len(pre_existing)} 列："
                f"{', '.join(pre_existing) if pre_existing else '无'}"
            )
            print(f"[migrate] 迁移后目标列 {len(COLUMNS) - len(missing)}/{len(COLUMNS)} 齐全")
            if missing:
                print(f"[migrate] 仍缺 {len(missing)} 列：{', '.join(missing)}")
            print(f"[migrate] 回填 {backfilled} 行（UPDATE enabled/version 的 NULL 行）")
            print(f"[migrate] 表内共 {total} 行")
            print(
                f"[migrate] 完成：新增 {len(added)} 列，"
                f"{len(pre_existing)} 列已存在，回填 {backfilled} 行"
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
