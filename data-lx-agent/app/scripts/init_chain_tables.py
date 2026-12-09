"""M0-1：在 dw 库建「连锁零食中枢」数据模型（只建表，不插数）

与旧模型（ver2 超市）的差异：
- 新增组织树 dim_org（总部/大区/省区/城市），门店挂城市节点，path 用于行级权限前缀匹配
- 订单拆成 订单头 fact_order + 订单行 fact_order_line（明细下钻）
- 新增预聚合 dws_store_day / dws_store_cate_day / ads_store_week / ads_store_month
- 新增 fact_target（达成率）与 snapshot_inventory（动销/缺货）
- dim_date 增加 week_key / month_key / year_key / is_holiday / is_promotion，周按月按自然周

管理连接使用 app_config.db_dw_admin（root）；dw_reader 保持只读（GRANT SELECT ON dw.* 已覆盖新表）。

用法：
    uv run python -m app.scripts.init_chain_tables
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# 依赖倒序：事实/汇总 → 维度
DROP_TABLES = [
    "fact_order_line",
    "fact_order",
    "fact_target",
    "snapshot_inventory",
    "dws_store_day",
    "dws_store_cate_day",
    "ads_store_week",
    "ads_store_month",
    "dim_channel",
    "dim_date",
    "dim_product",
    "dim_member",
    "dim_store",
    "dim_org",
    # 旧模型（ver2 超市）残留表
    "dim_region",
    "dim_customer",
]

DDL = [
    # ---------------- 维度 ----------------
    """CREATE TABLE IF NOT EXISTS dim_org (
        org_id     varchar(20)  NOT NULL COMMENT '组织节点ID',
        org_name   varchar(50)  NOT NULL COMMENT '组织名称',
        org_type   varchar(10)  NOT NULL COMMENT '总部/大区/省区/城市',
        parent_id  varchar(20)  DEFAULT NULL COMMENT '父节点',
        path       varchar(200) NOT NULL COMMENT '根到自身的ID路径，行级权限前缀匹配用',
        level      tinyint      NOT NULL COMMENT '层级 1-4',
        PRIMARY KEY (org_id),
        KEY idx_path (path),
        KEY idx_parent (parent_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='组织树'""",
    """CREATE TABLE IF NOT EXISTS dim_store (
        store_id   varchar(20)  NOT NULL,
        store_name varchar(100) NOT NULL,
        org_id     varchar(20)  NOT NULL COMMENT '所属城市节点',
        city       varchar(50)  DEFAULT NULL,
        store_type varchar(10)  DEFAULT '加盟' COMMENT '加盟/直营',
        area_sqm   int          DEFAULT NULL COMMENT '营业面积(㎡)，坪效用',
        open_date  int          DEFAULT NULL COMMENT '开业日期 yyyyMMdd',
        close_date int          DEFAULT NULL COMMENT '闭店日期，NULL 表示在营',
        status     varchar(10)  DEFAULT '营业' COMMENT '营业/闭店',
        PRIMARY KEY (store_id),
        KEY idx_org (org_id),
        KEY idx_open (open_date)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='门店维度'""",
    """CREATE TABLE IF NOT EXISTS dim_product (
        product_id       varchar(20) NOT NULL,
        sku              varchar(30) DEFAULT NULL,
        product_name     varchar(100) NOT NULL,
        category_l1      varchar(20) NOT NULL COMMENT '一级品类',
        category_l2      varchar(20) DEFAULT NULL COMMENT '二级品类',
        brand            varchar(50) DEFAULT NULL,
        is_private_label tinyint     DEFAULT 0 COMMENT '自有品牌 1/0',
        unit_price       decimal(18,2)       DEFAULT NULL COMMENT '标准售价',
        cost_price       decimal(18,2)       DEFAULT NULL COMMENT '成本价，算毛利用',
        PRIMARY KEY (product_id),
        KEY idx_cate (category_l1, category_l2)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品维度'""",
    """CREATE TABLE IF NOT EXISTS dim_member (
        member_id     varchar(20) NOT NULL,
        member_name   varchar(50) DEFAULT NULL,
        member_level  varchar(10) DEFAULT NULL COMMENT '钻石/黄金/白银/普通',
        register_date int         DEFAULT NULL,
        PRIMARY KEY (member_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='会员维度（来客数/会员渗透）'""",
    """CREATE TABLE IF NOT EXISTS dim_date (
        date_id      int          NOT NULL COMMENT 'yyyyMMdd',
        year          int          NOT NULL,
        quarter       varchar(2)   NOT NULL,
        month         int          NOT NULL,
        day           int          NOT NULL,
        weekday       varchar(10)  NOT NULL,
        week_key      varchar(8)   NOT NULL COMMENT 'ISO 自然周 如 2026-W49',
        month_key     varchar(7)   NOT NULL COMMENT '如 2026-12',
        year_key      int          NOT NULL,
        is_weekend    tinyint      DEFAULT 0,
        is_holiday    tinyint      DEFAULT 0,
        is_promotion  tinyint      DEFAULT 0 COMMENT '会员日/大促档期',
        PRIMARY KEY (date_id),
        KEY idx_week (week_key),
        KEY idx_month (month_key),
        KEY idx_year (year_key)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='日期维度'""",
    """CREATE TABLE IF NOT EXISTS dim_channel (
        channel_id   varchar(10) NOT NULL,
        channel_name varchar(50) NOT NULL,
        channel_type varchar(10) NOT NULL COMMENT '线上/线下',
        PRIMARY KEY (channel_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='渠道维度'""",
    # ---------------- 事实 ----------------
    """CREATE TABLE IF NOT EXISTS fact_order (
        order_id        varchar(32) NOT NULL,
        store_id        varchar(20) NOT NULL,
        date_id         int         NOT NULL,
        channel_id      varchar(10) DEFAULT NULL,
        member_id       varchar(20) DEFAULT NULL COMMENT 'NULL 表示非会员',
        order_amount    decimal(18,2)       DEFAULT NULL COMMENT '实收金额',
        order_qty       int         DEFAULT NULL COMMENT '件数',
        discount_amount decimal(18,2)       DEFAULT NULL COMMENT '优惠金额',
        PRIMARY KEY (order_id),
        KEY idx_store_date (store_id, date_id),
        KEY idx_date_store (date_id, store_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单头（明细下钻入口）'""",
    """CREATE TABLE IF NOT EXISTS fact_order_line (
        id          bigint      NOT NULL AUTO_INCREMENT,
        order_id    varchar(32) NOT NULL,
        line_no     smallint    NOT NULL,
        product_id  varchar(20) NOT NULL,
        store_id    varchar(20) NOT NULL COMMENT '冗余，明细按店查询',
        date_id     int         NOT NULL COMMENT '冗余，明细按日分区查询',
        category_l1 varchar(20) DEFAULT NULL COMMENT '冗余，结构分析',
        qty         int         DEFAULT NULL,
        amount      decimal(18,2)       DEFAULT NULL,
        PRIMARY KEY (id),
        KEY idx_order (order_id),
        KEY idx_date_store (date_id, store_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单行（200 亿级，生产环境应进列存）'""",
    # ---------------- 汇总 ----------------
    """CREATE TABLE IF NOT EXISTS dws_store_day (
        store_id   varchar(20) NOT NULL,
        date_id    int         NOT NULL,
        gmv        decimal(18,2)       DEFAULT NULL,
        orders     int         DEFAULT NULL,
        customers  int         DEFAULT NULL COMMENT '去重会员数',
        qty        int         DEFAULT NULL,
        sku_cnt    int         DEFAULT NULL COMMENT '动销 SKU 数',
        cost       decimal(18,2)       DEFAULT NULL COMMENT '销货成本，算毛利',
        PRIMARY KEY (store_id, date_id),
        KEY idx_date (date_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='门店×日 汇总（问数主力表）'""",
    """CREATE TABLE IF NOT EXISTS dws_store_cate_day (
        store_id    varchar(20) NOT NULL,
        category_l1 varchar(20) NOT NULL,
        date_id     int         NOT NULL,
        gmv         decimal(18,2)       DEFAULT NULL,
        qty         int         DEFAULT NULL,
        orders      int         DEFAULT NULL,
        PRIMARY KEY (store_id, category_l1, date_id),
        KEY idx_date (date_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='门店×品类×日 汇总（结构分析）'""",
    """CREATE TABLE IF NOT EXISTS ads_store_week (
        store_id  varchar(20) NOT NULL,
        week_key  varchar(8)  NOT NULL,
        gmv       decimal(18,2)       DEFAULT NULL,
        orders    int         DEFAULT NULL,
        customers int         DEFAULT NULL,
        aov       decimal(18,2)       DEFAULT NULL COMMENT '客单价',
        PRIMARY KEY (store_id, week_key),
        KEY idx_week (week_key)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='门店×周 汇总（周报/周会）'""",
    """CREATE TABLE IF NOT EXISTS ads_store_month (
        store_id  varchar(20) NOT NULL,
        month_key varchar(7)  NOT NULL,
        gmv       decimal(18,2)       DEFAULT NULL,
        orders    int         DEFAULT NULL,
        customers int         DEFAULT NULL,
        aov       decimal(18,2)       DEFAULT NULL,
        PRIMARY KEY (store_id, month_key),
        KEY idx_month (month_key)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='门店×月 汇总（月度考核）'""",
    # ---------------- 目标 / 库存 ----------------
    """CREATE TABLE IF NOT EXISTS fact_target (
        store_id   varchar(20) NOT NULL,
        month_key  varchar(7)  NOT NULL,
        target_gmv decimal(18,2)       DEFAULT NULL,
        PRIMARY KEY (store_id, month_key)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='门店月度目标（达成率）'""",
    """CREATE TABLE IF NOT EXISTS snapshot_inventory (
        store_id   varchar(20) NOT NULL,
        product_id varchar(20) NOT NULL,
        dt         int         NOT NULL COMMENT '快照日期',
        on_hand    int         DEFAULT NULL COMMENT '在库数量',
        status     varchar(10) DEFAULT '正常' COMMENT '正常/缺货/下架',
        PRIMARY KEY (store_id, product_id, dt),
        KEY idx_dt (dt)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='库存日快照（动销/缺货）'""",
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
            for table in DROP_TABLES:
                await conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
            for ddl in DDL:
                await conn.execute(text(ddl))
            result = await conn.execute(text("show tables"))
            tables = sorted(r[0] for r in result.fetchall())
            print(f"dw 库建表完成，共 {len(tables)} 张：")
            for t in tables:
                print("  -", t)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
