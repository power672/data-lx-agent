"""种子数据生成脚本：为 dw 库（连锁零售）生成可复现的模拟数据

规则见 openspec/changes/retail-rebrand/specs/r2-seed-data.md。
- 用 app_config.db_dw_admin 建独立 async engine（root），dw_reader 保持只读。
- random.seed(42) / numpy.seed(42)，任意时刻运行结果逐行一致。
- 幂等：先按依赖顺序 DELETE，再插入。
- 金额由 quantity × unit_price × discount 推导（discount ∈ [0.8, 1.0]）。
"""

import asyncio
import random
from datetime import date, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# ---- 维度定义 ----
# 城市 -> 大区（11 城）
CITY_REGION = {
    "上海": "R01", "杭州": "R01", "南京": "R01",
    "广州": "R02", "深圳": "R02",
    "成都": "R03", "重庆": "R03",
    "北京": "R04", "天津": "R04",
    "武汉": "R05", "长沙": "R05",
}
REGIONS = [
    ("R01", "华东", "上海,杭州,南京", "中国"),
    ("R02", "华南", "广州,深圳", "中国"),
    ("R03", "西南", "成都,重庆", "中国"),
    ("R04", "华北", "北京,天津", "中国"),
    ("R05", "华中", "武汉,长沙", "中国"),
]
# 门店：5 城各 2 家 + 6 城各 1 家 = 16
STORE_2CITY = ["上海", "杭州", "广州", "成都", "北京"]
STORE_1CITY = ["南京", "深圳", "重庆", "天津", "武汉", "长沙"]
STORE_TYPES = ["旗舰店", "标准店", "社区店"]
# 品类 -> (数量, 单价区间)
CATEGORY_SPEC = {
    "生鲜": (10, (5, 80)),
    "日化": (8, (15, 120)),
    "零食": (7, (3, 40)),
    "饮料": (5, (2, 15)),
}
# 品类热度权重
CATEGORY_HEAT = {"生鲜": 0.40, "日化": 0.20, "零食": 0.25, "饮料": 0.15}
# 会员等级
MEMBER_LEVELS = [("钻石", 0.10), ("黄金", 0.25), ("白银", 0.30), ("普通", 0.35)]
# 渠道
CHANNELS = [
    ("CH01", "门店收银", "线下"),
    ("CH02", "小程序", "线上"),
    ("CH03", "APP", "线上"),
    ("CH04", "第三方平台", "线上"),
]
# 月份权重（春节 1-2 月、618、双 11）
MONTH_WEIGHT = {1: 1.4, 2: 1.4, 3: 1.0, 4: 1.0, 5: 1.0, 6: 1.5,
                7: 1.0, 8: 1.0, 9: 1.0, 10: 1.0, 11: 1.8, 12: 1.0}


def _dim_date():
    rows = []
    d = date(2025, 1, 1)
    while d.year == 2025:
        weekday = d.strftime("%A")
        rows.append((
            int(d.strftime("%Y%m%d")), d.year, f"Q{(d.month - 1) // 3 + 1}",
            d.month, d.day, weekday, 1 if d.weekday() >= 5 else 0,
        ))
        d += timedelta(days=1)
    return rows


def _dim_store():
    rows = []
    idx = 1
    for city in STORE_2CITY:
        for n in range(2):
            rows.append((f"S{idx:03d}", f"{city}{'东西南北'[n]}路店", city,
                         CITY_REGION[city], STORE_TYPES[idx % 3], 20230101 + idx))
            idx += 1
    for city in STORE_1CITY:
        rows.append((f"S{idx:03d}", f"{city}中心店", city,
                     CITY_REGION[city], STORE_TYPES[idx % 3], 20230101 + idx))
        idx += 1
    return rows


def _dim_customer():
    rows = []
    # 按等级比例分配
    levels = []
    for name, ratio in MEMBER_LEVELS:
        levels.extend([name] * int(round(500 * ratio)))
    levels = levels[:500]
    while len(levels) < 500:
        levels.append("普通")
    random.shuffle(levels)
    cities = list(CITY_REGION.keys())
    for i, lvl in enumerate(levels):
        # 注册日期 2024-01 ~ 2025-12
        reg = date(2024, 1, 1) + timedelta(days=random.randint(0, 729))
        rows.append((
            f"C{i + 1:04d}", f"会员{i + 1:04d}", random.choice(["男", "女"]),
            lvl, int(reg.strftime("%Y%m%d")), random.choice(cities),
        ))
    return rows


def _dim_product():
    rows = []
    idx = 1
    brands = ["优选", "鲜到家", "洁净", "轻享", "元气"]
    for cat, (cnt, (lo, hi)) in CATEGORY_SPEC.items():
        for n in range(cnt):
            price = round(random.uniform(lo, hi), 2)
            rows.append((f"P{idx:03d}", f"{cat}商品{n + 1}", cat,
                         random.choice(brands), price))
            idx += 1
    return rows


def _allocate_orders(n=500, total=5000, cap=30, rep_rate=0.40):
    """会员下单次数：40% 复购会员线性递减 30->17，其余 60% 下 1 单。"""
    n_rep = int(round(n * rep_rate))
    n_one = n - n_rep
    remaining = total - n_one
    ks = np.array([max(2, min(cap, int(round(30 - 13 * i / (n_rep - 1)))))
                   for i in range(n_rep)])
    # 调整 sum 到 remaining
    diff = remaining - int(ks.sum())
    i = 0
    guard = 0
    while diff != 0 and guard < 500000:
        guard += 1
        idx = i % n_rep
        if diff > 0 and ks[idx] < cap:
            ks[idx] += 1
            diff -= 1
        elif diff < 0 and ks[idx] > 2:
            ks[idx] -= 1
            diff += 1
        i += 1
    full = np.concatenate([ks, np.ones(n_one, dtype=int)])
    random.shuffle(full)
    return full


def _month_counts(total=5000):
    tw = sum(MONTH_WEIGHT.values())
    counts = {m: int(round(total * w / tw)) for m, w in MONTH_WEIGHT.items()}
    diff = total - sum(counts.values())
    counts[11] += diff  # 用最大的月吸收误差
    return counts


async def main():
    random.seed(42)
    np.random.seed(42)

    # 维度数据
    dim_date = _dim_date()
    dim_region = REGIONS
    dim_store = _dim_store()
    dim_customer = _dim_customer()
    dim_product = _dim_product()
    dim_channel_list = CHANNELS

    # 会员下单次数 + 月度分布
    member_counts = _allocate_orders()
    month_counts = _month_counts()

    # 构造月份池 + 会员池，打乱配对
    month_pool = []
    for m, c in month_counts.items():
        month_pool.extend([m] * c)
    random.shuffle(month_pool)
    member_pool = []
    for idx, k in enumerate(member_counts):
        member_pool.extend([idx] * int(k))
    random.shuffle(member_pool)

    # 商品按品类分组
    products_by_cat = {}
    for pid, pname, cat, brand, price in dim_product:
        products_by_cat.setdefault(cat, []).append((pid, price))
    cats = list(CATEGORY_HEAT.keys())
    cat_probs = [CATEGORY_HEAT[c] for c in cats]

    # 门店按城市分组
    stores_by_city = {}
    for sid, sname, city, rid, stype, od in dim_store:
        stores_by_city.setdefault(city, []).append((sid, rid))

    # 生成订单
    orders = []
    seq = 0
    for i in range(5000):
        member_idx = int(member_pool[i])
        month = int(month_pool[i])
        cust_id = dim_customer[member_idx][0]
        cust_city = dim_customer[member_idx][5]

        # 门店：与会员城市匹配
        sid, region_id = random.choice(stores_by_city[cust_city])
        # 渠道
        ch_id = random.choice(dim_channel_list)[0]
        # 商品
        cat = random.choices(cats, weights=cat_probs)[0]
        pid, unit_price = random.choice(products_by_cat[cat])
        # 数量与金额
        qty = random.randint(1, 5)
        discount = round(random.uniform(0.80, 1.00), 2)
        amount = round(qty * unit_price * discount, 2)
        # 日期：该月随机一天（1~28，避免月末）
        day = random.randint(1, 28)
        date_id = int(f"2025{month:02d}{day:02d}")
        seq += 1
        order_id = f"ORD{date_id}{seq % 10000:04d}"

        orders.append((order_id, cust_id, pid, sid, ch_id, date_id, region_id, qty, amount))

    # 建 engine + 幂等写入
    cfg = app_config.db_dw_admin
    url = (f"mysql+asyncmy://{cfg.user}:{cfg.password}@{cfg.host}:{cfg.port}"
           f"/{cfg.database}?charset=utf8mb4")
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.begin() as conn:
            for t in ["fact_order", "dim_store", "dim_channel", "dim_customer",
                      "dim_product", "dim_region", "dim_date"]:
                await conn.execute(text(f"DELETE FROM {t}"))

            await conn.execute(text(
                "INSERT INTO dim_date (date_id,year,quarter,month,day,weekday,is_weekend) "
                "VALUES (:1,:2,:3,:4,:5,:6,:7)"),
                [{"1": r[0], "2": r[1], "3": r[2], "4": r[3], "5": r[4], "6": r[5], "7": r[6]} for r in dim_date])
            await conn.execute(text(
                "INSERT INTO dim_region (region_id,region_name,province,country) VALUES (:1,:2,:3,:4)"),
                [{"1": r[0], "2": r[1], "3": r[2], "4": r[3]} for r in dim_region])
            await conn.execute(text(
                "INSERT INTO dim_store (store_id,store_name,city,region_id,store_type,open_date) "
                "VALUES (:1,:2,:3,:4,:5,:6)"),
                [{"1": r[0], "2": r[1], "3": r[2], "4": r[3], "5": r[4], "6": r[5]} for r in dim_store])
            await conn.execute(text(
                "INSERT INTO dim_customer (customer_id,customer_name,gender,member_level,register_date,city) "
                "VALUES (:1,:2,:3,:4,:5,:6)"),
                [{"1": r[0], "2": r[1], "3": r[2], "4": r[3], "5": r[4], "6": r[5]} for r in dim_customer])
            await conn.execute(text(
                "INSERT INTO dim_product (product_id,product_name,category,brand,unit_price) "
                "VALUES (:1,:2,:3,:4,:5)"),
                [{"1": r[0], "2": r[1], "3": r[2], "4": r[3], "5": r[4]} for r in dim_product])
            await conn.execute(text(
                "INSERT INTO dim_channel (channel_id,channel_name,channel_type) VALUES (:1,:2,:3)"),
                [{"1": r[0], "2": r[1], "3": r[2]} for r in dim_channel_list])
            await conn.execute(text(
                "INSERT INTO fact_order (order_id,customer_id,product_id,store_id,channel_id,date_id,region_id,order_quantity,order_amount) "
                "VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9)"),
                [{"1": o[0], "2": o[1], "3": o[2], "4": o[3], "5": o[4],
                  "6": o[5], "7": o[6], "8": o[7], "9": o[8]} for o in orders])

            # 摘要
            repurchase = sum(1 for k in member_counts if k >= 2) / 500
            min_month = min(month_counts.values())
            print("=== 种子数据生成完成（seed=42）===")
            print(f"dim_date={len(dim_date)}  dim_region={len(dim_region)}  dim_store={len(dim_store)}")
            print(f"dim_customer={len(dim_customer)}  dim_product={len(dim_product)}  dim_channel={len(dim_channel_list)}")
            print(f"fact_order={len(orders)}")
            print(f"复购率={repurchase:.1%}   每月最小订单数={min_month}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
