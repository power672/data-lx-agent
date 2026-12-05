"""临时脚本：在 dw 库建出 7 张模拟数仓表（连锁零售），只建表不插数据

数据由 T2 的 seed_dw_data.py 生成。
管理连接使用 app_config.db_dw_admin（root），dw_reader 保持只读账号不变。
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# 建表 DDL：先维度表、后事实表（依据 specs/r1-schema-and-metrics.md）
DDL = [
    """CREATE TABLE IF NOT EXISTS dim_date (
        date_id int primary key,
        year int,
        quarter varchar(2),
        month int,
        day int,
        weekday varchar(10),
        is_weekend tinyint
    )""",
    """CREATE TABLE IF NOT EXISTS dim_region (
        region_id varchar(20) primary key,
        region_name varchar(50),
        province varchar(50),
        country varchar(50)
    )""",
    """CREATE TABLE IF NOT EXISTS dim_customer (
        customer_id varchar(20) primary key,
        customer_name varchar(50),
        gender varchar(10),
        member_level varchar(20),
        register_date int,
        city varchar(50)
    )""",
    """CREATE TABLE IF NOT EXISTS dim_product (
        product_id varchar(20) primary key,
        product_name varchar(200),
        category varchar(50),
        brand varchar(50),
        unit_price float
    )""",
    """CREATE TABLE IF NOT EXISTS dim_store (
        store_id varchar(20) primary key,
        store_name varchar(100),
        city varchar(50),
        region_id varchar(20),
        store_type varchar(20),
        open_date int
    )""",
    """CREATE TABLE IF NOT EXISTS dim_channel (
        channel_id varchar(20) primary key,
        channel_name varchar(50),
        channel_type varchar(20)
    )""",
    """CREATE TABLE IF NOT EXISTS fact_order (
        order_id varchar(30) primary key,
        customer_id varchar(20),
        product_id varchar(20),
        store_id varchar(20),
        channel_id varchar(20),
        date_id int,
        region_id varchar(20),
        order_quantity int,
        order_amount float
    )""",
]

# DROP 顺序：事实表 → 维度表（按依赖倒序）
DROP_ORDER = [
    "fact_order",
    "dim_store",
    "dim_channel",
    "dim_customer",
    "dim_product",
    "dim_region",
    "dim_date",
]


async def main():
    cfg = app_config.db_dw_admin
    url = (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.begin() as conn:
            # 建表前按依赖顺序清空旧表
            for table in DROP_ORDER:
                await conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
            for ddl in DDL:
                await conn.execute(text(ddl))
            result = await conn.execute(text("show tables"))
            tables = [r[0] for r in result.fetchall()]
            print("dw 库建表完成，现有表:", tables)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
