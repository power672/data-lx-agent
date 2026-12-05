"""临时脚本：在 dw 库建出 5 张模拟数仓表 + 插入示例数据

仅用于验证 T7/T8 的 repository 能从 dw 库读取表结构。验证后删除。
"""

import asyncio

from sqlalchemy import text

from app.clients import dw_mysql_client_manager

# 5 张表 DDL（依据文档 2.2.2 表结构定义）
DDL = [
    """CREATE TABLE IF NOT EXISTS dim_date (
        date_id int primary key,
        year int,
        quarter varchar(2),
        month int,
        day int
    )""",
    """CREATE TABLE IF NOT EXISTS dim_region (
        region_id varchar(20) primary key,
        province varchar(50),
        region_name varchar(50),
        country varchar(50)
    )""",
    """CREATE TABLE IF NOT EXISTS dim_customer (
        customer_id varchar(20) primary key,
        customer_name varchar(50),
        gender varchar(10),
        member_level varchar(20)
    )""",
    """CREATE TABLE IF NOT EXISTS dim_product (
        product_id varchar(20) primary key,
        product_name varchar(200),
        category varchar(50),
        brand varchar(50)
    )""",
    """CREATE TABLE IF NOT EXISTS fact_order (
        order_id varchar(30) primary key,
        customer_id varchar(20),
        product_id varchar(20),
        date_id int,
        region_id varchar(20),
        order_quantity int,
        order_amount float
    )""",
]

# 示例数据
INSERT_SQL = [
    "INSERT INTO dim_date VALUES (20250101, 2025, 'Q1', 1, 1), (20250102, 2025, 'Q1', 1, 2)",
    "INSERT INTO dim_region VALUES ('R001', '四川', '西南', '中国'), ('R002', '浙江', '华东', '中国')",
    "INSERT INTO dim_customer VALUES ('C001', '张三', '男', '黄金'), ('C002', '李四', '女', '钻石')",
    "INSERT INTO dim_product VALUES ('P001', '丽江古城纯玩3日游', '跟团游', '携程旅行'), ('P002', '西湖一日游', '一日游', '飞猪旅行')",
    "INSERT INTO fact_order VALUES ('ORD20250101001', 'C001', 'P001', 20250101, 'R001', 2, 1998.0), ('ORD20250101002', 'C002', 'P002', 20250102, 'R002', 1, 299.0)",
]


async def main():
    dw_mysql_client_manager.init()
    async with dw_mysql_client_manager.session_factory() as session:
        for ddl in DDL:
            await session.execute(text(ddl))
        for ins in INSERT_SQL:
            await session.execute(text(ins))
        await session.commit()
        result = await session.execute(text("show tables"))
        tables = [r[0] for r in result.fetchall()]
        print("dw 库建表完成，现有表:", tables)


if __name__ == "__main__":
    asyncio.run(main())
