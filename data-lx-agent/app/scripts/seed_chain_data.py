"""M0-2：连锁零食中枢 · 参数化造数脚本

三段式：numpy 批量生成 →（可选）分片 CSV → 多行 INSERT 入库 → manifest 对账。

为什么不用逐行 executemany：
    1 亿行要 4~10 小时；numpy + 多行 INSERT 同样数据 10~20 分钟。

档位（按 16GB 笔记本校准）：
    L0 开发档   100 店 ×  30 天 × 300 单/日 ≈   90 万单 /  500 万行
    L1 演示档   300 店 ×  90 天 × 300 单/日 ≈  810 万单 / 4500 万行
    L2 压缩档  2000 店 × 365 天 ×  40 单/日 ≈ 2920 万单（明细可只留窗口）

用法：
    # L0（先验证速度）
    uv run python -m app.scripts.seed_chain_data --stores 100 --days 30 --orders-per-day 300

    # L1
    uv run python -m app.scripts.seed_chain_data --stores 300 --days 90 --orders-per-day 300

    # L2 压缩档（明细只留最近 90 天）
    uv run python -m app.scripts.seed_chain_data --stores 2000 --days 365 \
        --orders-per-day 40 --detail-window-days 90

幂等：先 TRUNCATE 事实/汇总表（维度表 REPLACE 前先 DELETE），重复执行不产生重复数据。
可复现：同一 --seed 生成的数据逐行一致（按天派生 rng）。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# ============================== 业务配置 ==============================

# 大区 → 省区 → 城市
REGIONS: list[tuple[str, str, list[tuple[str, str, list[str]]]]] = [
    ("R01", "华东", [
        ("P01", "上海", ["上海"]),
        ("P02", "江苏", ["南京", "苏州", "无锡"]),
        ("P03", "浙江", ["杭州", "宁波", "温州"]),
        ("P04", "安徽", ["合肥"]),
    ]),
    ("R02", "华南", [
        ("P05", "广东", ["广州", "深圳", "东莞", "佛山"]),
        ("P06", "广西", ["南宁"]),
    ]),
    ("R03", "华中", [
        ("P07", "湖南", ["长沙", "株洲"]),
        ("P08", "湖北", ["武汉", "宜昌"]),
        ("P09", "江西", ["南昌"]),
    ]),
    ("R04", "西南", [
        ("P10", "四川", ["成都", "绵阳"]),
        ("P11", "重庆", ["重庆"]),
        ("P12", "贵州", ["贵阳"]),
    ]),
    ("R05", "华北", [
        ("P13", "北京", ["北京"]),
        ("P14", "天津", ["天津"]),
        ("P15", "河北", ["石家庄"]),
    ]),
]

# 一级品类 → (SKU 占比, 售价区间, 二级品类)
# 售价按量贩零食实际带校准：单件均价约 4~5 元、单均 5 件左右 → 客单价 ≈ 35 元（公开口径）
CATEGORIES: dict[str, tuple[float, tuple[float, float], list[str]]] = {
    "辣条": (0.14, (1.6, 5.2), ["面筋", "豆干", "魔芋"]),
    "膨化": (0.16, (2.0, 6.5), ["薯片", "虾条", "爆米花"]),
    "糖巧": (0.12, (2.4, 10.5), ["软糖", "巧克力", "棒棒糖"]),
    "饮料": (0.18, (1.0, 4.0), ["气泡水", "果汁", "茶饮"]),
    "烘焙": (0.10, (2.4, 8.1), ["面包", "蛋糕", "蛋卷"]),
    "坚果": (0.09, (4.0, 16.2), ["瓜子", "开心果", "混合坚果"]),
    "肉脯": (0.07, (3.2, 12.2), ["猪肉脯", "牛肉干", "鸡肉肠"]),
    "果干": (0.06, (2.8, 9.3), ["芒果干", "葡萄干", "山楂条"]),
    "饼干": (0.08, (2.0, 6.9), ["曲奇", "苏打", "夹心"]),
}

BRANDS = ["优选", "轻享", "元气", "鲜到家", "小饿", "咔滋", "果然", "醇香", "日尝", "满分"]
STORE_SUFFIX = ["人民路", "解放路", "中山路", "万达广场", "步行街", "大学城", "高铁站",
                "老城区", "新城", "美食街", "市场口", "小学旁"]
CHANNELS = [("CH01", "门店收银", "线下"), ("CH02", "外卖", "线上"),
            ("CH03", "小程序", "线上"), ("CH04", "第三方平台", "线上")]
MEMBER_LEVELS = [("钻石", 0.08), ("黄金", 0.22), ("白银", 0.30), ("普通", 0.40)]

# ============================== 参数 ==============================


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="连锁零食中枢造数")
    p.add_argument("--stores", type=int, default=100, help="门店数（L0=100 / L1=300 / L2=2000）")
    p.add_argument("--days", type=int, default=30, help="自然日天数")
    p.add_argument("--orders-per-day", type=float, default=300, help="单店日均单量（基准）")
    p.add_argument("--lines-per-order", type=float, default=4.6, help="单均行数")
    p.add_argument("--members", type=int, default=5000, help="会员数")
    p.add_argument("--products", type=int, default=1000, help="SKU 数")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--end-date", type=str, default=None, help="数据截止日 yyyyMMdd，默认今天")
    p.add_argument("--detail-window-days", type=int, default=0,
                   help=">0 时明细只保留最近 N 天（历史只留汇总），用于 L2 压缩档")
    p.add_argument("--out", type=str, default="data/chain", help="CSV/manifest 输出目录")
    p.add_argument("--write-csv", action="store_true", help="额外落 CSV（大数据量会慢）")
    p.add_argument("--with-inventory", action="store_true", help="生成库存日快照（抽样）")
    p.add_argument("--batch", type=int, default=2000, help="单条 INSERT 的行数")
    return p.parse_args()


# ============================== 维度生成 ==============================


def build_orgs() -> tuple[list[tuple], dict[str, str], list[tuple[str, str, str]]]:
    """返回 (org 行, 城市名→org_id, [(城市, 省区名, 大区名)])"""
    rows: list[tuple] = []
    city_org: dict[str, str] = {}
    city_meta: list[tuple[str, str, str]] = []

    rows.append(("HQ", "总部", "总部", None, "/HQ/", 1))
    for rid, rname, provinces in REGIONS:
        rpath = f"/HQ/{rid}/"
        rows.append((rid, rname, "大区", "HQ", rpath, 2))
        for pid, pname, cities in provinces:
            pid_full = f"{rid}-{pid}"
            ppath = f"{rpath}{pid_full}/"
            rows.append((pid_full, pname, "省区", rid, ppath, 3))
            for city in cities:
                cid = f"{pid_full}-{city}"
                cpath = f"{ppath}{cid}/"
                rows.append((cid, city, "城市", pid_full, cpath, 4))
                city_org[city] = cid
                city_meta.append((city, pname, rname))
    return rows, city_org, city_meta


def build_stores(n: int, city_org: dict[str, str], city_meta: list[tuple],
                 rng: np.random.Generator) -> list[tuple]:
    """门店分配到城市；规模因子长尾（头部 5% 约占 25% GMV）。"""
    cities = [c[0] for c in city_meta]
    # 权重：一线/新一线城市店更多
    weight = {"上海": 6, "北京": 5, "深圳": 5, "广州": 4, "杭州": 3, "成都": 3,
              "南京": 2.5, "武汉": 2.5, "重庆": 2.5, "苏州": 2, "长沙": 2, "东莞": 2,
              "宁波": 1.5, "佛山": 1.5, "合肥": 1.5, "西安": 1.5}
    w = np.array([weight.get(c, 1.0) for c in cities], dtype=float)
    w /= w.sum()
    # 至少每城 1 家（n >= 城市数时），其余按权重分配
    alloc = np.ones(len(cities), dtype=int) if n >= len(cities) else np.zeros(len(cities), dtype=int)
    rest = n - alloc.sum()
    if rest > 0:
        extra = rng.multinomial(rest, w)
        alloc += extra

    rows: list[tuple] = []
    sid = 0
    start = date(2019, 1, 1).toordinal()
    end = date(2026, 1, 1).toordinal()
    for ci, city in enumerate(cities):
        for k in range(int(alloc[ci])):
            sid += 1
            store_id = f"S{sid:05d}"
            stype = "加盟" if rng.random() > 0.15 else "直营"
            area = int(rng.integers(90, 181))
            open_ord = int(rng.integers(start, end))
            open_date = int(date.fromordinal(open_ord).strftime("%Y%m%d"))
            # 每月约 0.5% 闭店 → 少量历史门店已闭店
            closed = rng.random() < 0.02
            close_date = None
            status = "营业"
            if closed:
                close_ord = int(rng.integers(max(open_ord + 180, end - 400), end))
                close_date = int(date.fromordinal(close_ord).strftime("%Y%m%d"))
                status = "闭店"
            name = f"{city}{STORE_SUFFIX[(sid + ci) % len(STORE_SUFFIX)]}店"
            rows.append((store_id, name, city_org[city], city, stype, area,
                         open_date, close_date, status))
    return rows


def build_products(n: int, rng: np.random.Generator) -> list[tuple]:
    cats = list(CATEGORIES)
    probs = np.array([CATEGORIES[c][0] for c in cats], dtype=float)
    probs /= probs.sum()
    counts = rng.multinomial(n, probs)
    rows: list[tuple] = []
    pid = 0
    for cat, cnt in zip(cats, counts):
        _, (lo, hi), subs = CATEGORIES[cat]
        for _ in range(int(cnt)):
            pid += 1
            price = float(np.round(rng.uniform(lo, hi), 1))
            # 毛利率 18%~22%（量贩零食公开区间）
            margin = float(rng.uniform(0.18, 0.22))
            private = bool(rng.random() < 0.20)
            brand = "自营" if private else BRANDS[int(rng.integers(0, len(BRANDS)))]
            sub = subs[int(rng.integers(0, len(subs)))]
            rows.append((f"P{pid:05d}", f"SKU{pid:06d}", f"{sub}{pid:04d}",
                         cat, sub, brand, 1 if private else 0, price,
                         round(price * (1 - margin), 2)))
    return rows


def build_members(n: int, rng: np.random.Generator) -> list[tuple]:
    rows = []
    levels = [lv for lv, _ in MEMBER_LEVELS]
    p = np.array([r for _, r in MEMBER_LEVELS], dtype=float)
    p /= p.sum()
    lv_idx = rng.choice(len(levels), size=n, p=p)
    for i in range(n):
        reg = date(2023, 1, 1) + timedelta(days=int(rng.integers(0, 1400)))
        rows.append((f"M{i + 1:06d}", f"会员{i + 1:06d}", levels[int(lv_idx[i])],
                     int(reg.strftime("%Y%m%d"))))
    return rows


def build_dates(start: date, end: date) -> tuple[list[tuple], dict[int, dict]]:
    rows, meta = [], {}
    d = start
    while d <= end:
        date_id = int(d.strftime("%Y%m%d"))
        iso = d.isocalendar()
        week_key = f"{iso.year}-W{iso.week:02d}"
        month_key = d.strftime("%Y-%m")
        # 会员日：每月 8 号；大促：6/18、11/11
        promo = 1 if (d.day == 8 or (d.month, d.day) in [(6, 18), (11, 11)]) else 0
        holiday = 1 if (d.month, d.day) in [(1, 1), (5, 1), (10, 1), (10, 2), (10, 3)] else 0
        rows.append((date_id, d.year, f"Q{(d.month - 1) // 3 + 1}", d.month, d.day,
                     d.strftime("%A"), week_key, month_key, d.year,
                     1 if d.weekday() >= 5 else 0, holiday, promo))
        meta[date_id] = {"week": week_key, "month": month_key, "month_num": d.month,
                         "dow": d.weekday(), "promo": promo, "holiday": holiday}
        d += timedelta(days=1)
    return rows, meta


# ============================== 入库工具 ==============================


def _lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (bool, np.bool_)):
        return "1" if v else "0"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        f = float(v)
        return "NULL" if not np.isfinite(f) else f"{f:.4f}"
    s = str(v).replace("\\", "\\\\").replace("'", "''")
    return f"'{s}'"


async def bulk_insert(conn, table: str, cols: list[str], rows: list[tuple], batch: int):
    if not rows:
        return
    head = f"INSERT INTO {table} ({','.join(cols)}) VALUES "
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        values = ",".join("(" + ",".join(_lit(v) for v in r) + ")" for r in chunk)
        await conn.execute(text(head + values))


def _nunique(group: np.ndarray, value: np.ndarray, n_group: int, n_value: int) -> np.ndarray:
    """按 group 统计去重 value 数（numpy 实现，避免引入 pandas）。"""
    if group.size == 0:
        return np.zeros(n_group, dtype=np.int64)
    key = group.astype(np.int64) * np.int64(n_value) + value.astype(np.int64)
    uniq = np.unique(key)
    return np.bincount(uniq // n_value, minlength=n_group)


def write_csv(path: Path, header: list[str], rows: list[tuple]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


# ============================== 主流程 ==============================


async def main():
    args = parse_args()
    t0 = time.time()

    end = (datetime.strptime(args.end_date, "%Y%m%d").date()
           if args.end_date else date.today())
    start = end - timedelta(days=args.days - 1)
    detail_start = (end - timedelta(days=args.detail_window_days - 1)
                    if args.detail_window_days > 0 else start)

    org_rows, city_org, city_meta = build_orgs()
    rng_dim = np.random.default_rng(args.seed)
    store_rows = build_stores(args.stores, city_org, city_meta, rng_dim)
    product_rows = build_products(args.products, rng_dim)
    member_rows = build_members(args.members, rng_dim)
    date_rows, date_meta = build_dates(start, end)

    # 商品抽样概率：按品类占比，价格越贵权重略降（需求弹性）
    unit_price = np.array([r[7] for r in product_rows], dtype=float)
    cost_price = np.array([r[8] for r in product_rows], dtype=float)
    cat_of_product = np.array([list(CATEGORIES).index(r[3]) for r in product_rows])
    cat_weight = np.array([CATEGORIES[c][0] for c in CATEGORIES], dtype=float)
    cat_weight /= cat_weight.sum()
    price_factor = np.clip(50.0 / unit_price, 0.4, 3.0) ** 0.3
    prod_p = cat_weight[cat_of_product] * price_factor
    prod_p = prod_p / prod_p.sum()

    # 门店规模因子：对数正态长尾，归一化到均值 1
    store_scale = np.random.default_rng(args.seed + 1).lognormal(0, 0.42, len(store_rows))
    store_scale = np.clip(store_scale, 0.32, 2.6)
    store_scale = store_scale / store_scale.mean()
    # 门店营业状态：闭店的门店不出单
    active = np.array([r[8] == "营业" for r in store_rows])
    # 开业/闭店日：门店只在 [open_date, close_date] 之间出单（SSSG/新店判断的前提）
    open_arr = np.array([r[6] for r in store_rows], dtype=np.int64)
    close_arr = np.array([r[7] if r[7] else 0 for r in store_rows], dtype=np.int64)
    n_store = len(store_rows)
    n_prod = len(product_rows)
    n_cat = len(CATEGORIES)
    cat_index = {c: i for i, c in enumerate(CATEGORIES)}

    cfg = app_config.db_dw_admin
    url = (f"mysql+asyncmy://{cfg.user}:{cfg.password}"
           f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4")
    engine = create_async_engine(url, pool_pre_ping=True, pool_size=5)

    totals = {t: 0 for t in ["dim_org", "dim_store", "dim_product", "dim_member", "dim_date",
                             "dim_channel", "fact_order", "fact_order_line",
                             "dws_store_day", "dws_store_cate_day",
                             "ads_store_week", "ads_store_month", "fact_target"]}
    if args.with_inventory:
        totals["snapshot_inventory"] = 0
    gmv_total = 0.0

    # week/month 累加器：key -> [gmv, orders, customers, qty]
    week_acc: dict[tuple[str, str], list] = {}
    month_acc: dict[tuple[str, str], list] = {}
    month_customers: dict[tuple[str, str], set] = {}

    try:
        async with engine.begin() as conn:
            for t in totals:
                await conn.execute(text(f"TRUNCATE TABLE {t}"))

            await bulk_insert(conn, "dim_org",
                              ["org_id", "org_name", "org_type", "parent_id", "path", "level"],
                              org_rows, args.batch)
            await bulk_insert(conn, "dim_store",
                              ["store_id", "store_name", "org_id", "city", "store_type",
                               "area_sqm", "open_date", "close_date", "status"],
                              store_rows, args.batch)
            await bulk_insert(conn, "dim_product",
                              ["product_id", "sku", "product_name", "category_l1", "category_l2",
                               "brand", "is_private_label", "unit_price", "cost_price"],
                              product_rows, args.batch)
            await bulk_insert(conn, "dim_member",
                              ["member_id", "member_name", "member_level", "register_date"],
                              member_rows, args.batch)
            await bulk_insert(conn, "dim_date",
                              ["date_id", "year", "quarter", "month", "day", "weekday",
                               "week_key", "month_key", "year_key", "is_weekend",
                               "is_holiday", "is_promotion"], date_rows, args.batch)
            await bulk_insert(conn, "dim_channel",
                              ["channel_id", "channel_name", "channel_type"], CHANNELS, args.batch)
            totals["dim_org"] = len(org_rows)
            totals["dim_store"] = len(store_rows)
            totals["dim_product"] = len(product_rows)
            totals["dim_member"] = len(member_rows)
            totals["dim_date"] = len(date_rows)
            totals["dim_channel"] = len(CHANNELS)

        if args.write_csv:
            out = Path(args.out)
            write_csv(out / "dim_org.csv",
                      ["org_id", "org_name", "org_type", "parent_id", "path", "level"], org_rows)
            write_csv(out / "dim_store.csv",
                      ["store_id", "store_name", "org_id", "city", "store_type", "area_sqm",
                       "open_date", "close_date", "status"], store_rows)
            write_csv(out / "dim_product.csv",
                      ["product_id", "sku", "product_name", "category_l1", "category_l2",
                       "brand", "is_private_label", "unit_price", "cost_price"], product_rows)
            write_csv(out / "dim_date.csv",
                      ["date_id", "year", "quarter", "month", "day", "weekday", "week_key",
                       "month_key", "year_key", "is_weekend", "is_holiday", "is_promotion"],
                      date_rows)

        # ---------------- 逐日生成 ----------------
        day_idx = 0
        for date_id, meta in date_meta.items():
            day_idx += 1
            # 派生 rng：同 seed 下逐日一致，便于复现
            rng = np.random.default_rng(args.seed * 100003 + date_id)

            dow_factor = [0.92, 0.95, 0.98, 1.0, 1.05, 1.40, 1.32][meta["dow"]]
            month_factor = {1: 1.30, 2: 1.25, 3: 0.95, 4: 0.95, 5: 1.0, 6: 1.15,
                            7: 1.0, 8: 1.02, 9: 1.0, 10: 1.12, 11: 1.20, 12: 1.05}[meta["month_num"]]
            promo_factor = 1.85 if meta["promo"] else 1.0
            holiday_factor = 1.25 if meta["holiday"] else 1.0

            lam = (args.orders_per_day * store_scale
                   * dow_factor * month_factor * promo_factor * holiday_factor)
            day_active = (open_arr <= date_id) & ((close_arr == 0) | (close_arr >= date_id))
            lam = np.where(day_active, np.clip(lam, 0.3, 3000.0), 0.0)
            n_orders_by_store = rng.poisson(lam)
            total_orders = int(n_orders_by_store.sum())
            if total_orders == 0:
                continue

            store_idx = np.repeat(np.arange(n_store), n_orders_by_store)
            starts = np.cumsum(n_orders_by_store) - n_orders_by_store
            seq = np.arange(total_orders) - starts[store_idx]

            # 每单行数：均值 ≈ lines_per_order
            lines = 1 + rng.poisson(max(args.lines_per_order - 1, 0.1), total_orders)
            lines = np.clip(lines, 1, 10)
            total_lines = int(lines.sum())
            line_order = np.repeat(np.arange(total_orders), lines)

            # 明细
            prod_idx = rng.choice(n_prod, size=total_lines, p=prod_p)
            qty = 1 + rng.poisson(0.85, total_lines)
            qty = np.clip(qty, 1, 5)
            discount = rng.uniform(0.82, 1.0, total_orders)
            if meta["promo"]:
                discount = rng.uniform(0.72, 0.92, total_orders)
            line_amount = qty * unit_price[prod_idx] * discount[line_order]
            line_amount = np.round(line_amount, 2)

            order_amount = np.bincount(line_order, weights=line_amount, minlength=total_orders)
            # 金额统一在这里落 2 位小数：明细、日汇总、周月汇总必须用同一个数组，
            # 否则明细四舍五入后重算 ≠ 汇总（会被对账抓出来）
            order_amount = np.round(order_amount, 2)
            order_qty = np.bincount(line_order, weights=qty, minlength=total_orders).astype(np.int64)
            order_cost = np.bincount(line_order, weights=qty * cost_price[prod_idx],
                                     minlength=total_orders)
            orig_amount = np.bincount(line_order, weights=qty * unit_price[prod_idx],
                                      minlength=total_orders)

            channel_idx = rng.choice(len(CHANNELS), size=total_orders, p=[0.74, 0.12, 0.09, 0.05])
            is_member = rng.random(total_orders) < 0.62
            member_idx = np.where(is_member, rng.integers(0, len(member_rows), total_orders), -1)

            order_ids = [f"{date_id}{s:05d}{q:05d}" for s, q in zip(store_idx.tolist(), seq.tolist())]

            line_store = store_idx[line_order]
            line_cat = cat_of_product[prod_idx]

            # ---- 组装入库 ----
            in_detail_window = date_id >= int(detail_start.strftime("%Y%m%d"))
            order_rows_out = [
                (oid, f"S{int(s) + 1:05d}", date_id, CHANNELS[int(c)][0],
                 (f"M{int(m) + 1:06d}" if m >= 0 else None),
                 float(round(a, 2)), int(q), float(round(max(o - a, 0), 2)))
                for oid, s, c, m, a, q, o in zip(
                    order_ids, store_idx, channel_idx, member_idx,
                    order_amount, order_qty, orig_amount)
            ]
            # line_no 用订单内序号（0 起）
            line_no = (np.arange(total_lines)
                       - np.repeat(np.cumsum(lines) - lines, lines))
            line_rows_out = [
                (order_ids[int(o)], int(n) + 1, f"P{int(p) + 1:05d}",
                 f"S{int(s) + 1:05d}", date_id,
                 list(CATEGORIES)[int(c)], int(qq), float(am))
                for o, n, p, s, c, qq, am in zip(
                    line_order, line_no, prod_idx, line_store, line_cat, qty, line_amount)
            ]

            # ---- 汇总 ----
            gmv_by_store = np.bincount(store_idx, weights=order_amount, minlength=n_store)
            ord_by_store = np.bincount(store_idx, minlength=n_store)
            qty_by_store = np.bincount(store_idx, weights=order_qty, minlength=n_store).astype(np.int64)
            cost_by_store = np.bincount(store_idx, weights=order_cost, minlength=n_store)
            mem_mask = member_idx >= 0
            cust_by_store = _nunique(store_idx[mem_mask], member_idx[mem_mask],
                                     n_store, len(member_rows))
            sku_by_store = _nunique(line_store, prod_idx, n_store, n_prod)

            dws_rows = [
                (f"S{i + 1:05d}", date_id, float(round(gmv_by_store[i], 2)),
                 int(ord_by_store[i]), int(cust_by_store[i]), int(qty_by_store[i]),
                 int(sku_by_store[i]), float(round(cost_by_store[i], 2)))
                for i in range(n_store) if ord_by_store[i] > 0
            ]

            pair = line_store.astype(np.int64) * n_cat + line_cat.astype(np.int64)
            uniq_pair, inv = np.unique(pair, return_inverse=True)
            cat_gmv = np.bincount(inv, weights=line_amount)
            cat_qty = np.bincount(inv, weights=qty).astype(np.int64)
            cat_orders = np.bincount(inv, weights=np.ones(total_lines)).astype(np.int64)
            cate_rows = [
                (f"S{int(k) // n_cat + 1:05d}", list(CATEGORIES)[int(k) % n_cat], date_id,
                 float(round(cat_gmv[j], 2)), int(cat_qty[j]), int(cat_orders[j]))
                for j, k in enumerate(uniq_pair.tolist())
            ]

            # 按门店汇总后累加到周/月
            for i in range(n_store):
                if ord_by_store[i] == 0:
                    continue
                sk = f"S{i + 1:05d}"
                wk = (sk, meta["week"])
                acc = week_acc.setdefault(wk, [0.0, 0, 0])
                acc[0] += float(gmv_by_store[i])
                acc[1] += int(ord_by_store[i])
                acc[2] += int(cust_by_store[i])
                mk = (sk, meta["month"])
                acc2 = month_acc.setdefault(mk, [0.0, 0, 0])
                acc2[0] += float(gmv_by_store[i])
                acc2[1] += int(ord_by_store[i])
                acc2[2] += int(cust_by_store[i])

            async with engine.begin() as conn:
                if in_detail_window:
                    await bulk_insert(conn, "fact_order",
                                      ["order_id", "store_id", "date_id", "channel_id",
                                       "member_id", "order_amount", "order_qty", "discount_amount"],
                                      order_rows_out, args.batch)
                    await bulk_insert(conn, "fact_order_line",
                                      ["order_id", "line_no", "product_id", "store_id",
                                       "date_id", "category_l1", "qty", "amount"],
                                      line_rows_out, args.batch // 2)
                    totals["fact_order"] += len(order_rows_out)
                    totals["fact_order_line"] += len(line_rows_out)
                await bulk_insert(conn, "dws_store_day",
                                  ["store_id", "date_id", "gmv", "orders", "customers",
                                   "qty", "sku_cnt", "cost"], dws_rows, args.batch)
                await bulk_insert(conn, "dws_store_cate_day",
                                  ["store_id", "category_l1", "date_id", "gmv", "qty", "orders"],
                                  cate_rows, args.batch)
                totals["dws_store_day"] += len(dws_rows)
                totals["dws_store_cate_day"] += len(cate_rows)

            gmv_total += float(order_amount.sum())

            if args.write_csv and in_detail_window:
                out = Path(args.out)
                write_csv(out / f"fact_order_{date_id}.csv",
                          ["order_id", "store_id", "date_id", "channel_id", "member_id",
                           "order_amount", "order_qty", "discount_amount"], order_rows_out)
                write_csv(out / f"fact_order_line_{date_id}.csv",
                          ["order_id", "line_no", "product_id", "store_id", "date_id",
                           "category_l1", "qty", "amount"], line_rows_out)

            if day_idx % 10 == 0 or day_idx == len(date_meta):
                elapsed = time.time() - t0
                print(f"  [{day_idx}/{len(date_meta)}] {date_id} 单量={total_orders:,} "
                      f"行数={total_lines:,} 累计单={totals['fact_order']:,} "
                      f"累计行={totals['fact_order_line']:,} 用时={elapsed:.0f}s")

        # ---------------- 周/月汇总落库 ----------------
        week_rows = []
        for (sk, wk), (g, o, c) in week_acc.items():
            aov = round(g / o, 2) if o else None
            week_rows.append((sk, wk, round(g, 2), o, c, aov))
        month_rows = []
        for (sk, mk), (g, o, c) in month_acc.items():
            aov = round(g / o, 2) if o else None
            month_rows.append((sk, mk, round(g, 2), o, c, aov))

        rng_t = np.random.default_rng(args.seed + 7)
        target_rows = []
        for sk, mk, g, o, c, aov in month_rows:
            target_rows.append((sk, mk, round(g * float(rng_t.uniform(0.95, 1.15)), 2)))

        async with engine.begin() as conn:
            await bulk_insert(conn, "ads_store_week",
                              ["store_id", "week_key", "gmv", "orders", "customers", "aov"],
                              week_rows, args.batch)
            await bulk_insert(conn, "ads_store_month",
                              ["store_id", "month_key", "gmv", "orders", "customers", "aov"],
                              month_rows, args.batch)
            await bulk_insert(conn, "fact_target",
                              ["store_id", "month_key", "target_gmv"], target_rows, args.batch)
        totals["ads_store_week"] = len(week_rows)
        totals["ads_store_month"] = len(month_rows)
        totals["fact_target"] = len(target_rows)

        # ---------------- 库存快照（抽样） ----------------
        if args.with_inventory:
            inv_rows = []
            rng_inv = np.random.default_rng(args.seed + 11)
            sample_size = min(200, n_prod)
            for date_id in list(date_meta)[::7]:
                prod_sample = rng_inv.choice(n_prod, size=sample_size, replace=False)
                for i in range(n_store):
                    if not active[i]:
                        continue
                    on_hand = rng_inv.integers(0, 80, sample_size)
                    for p, oh in zip(prod_sample, on_hand):
                        status = "缺货" if oh == 0 else ("下架" if rng_inv.random() < 0.01 else "正常")
                        inv_rows.append((f"S{i + 1:05d}", f"P{int(p) + 1:05d}",
                                         date_id, int(oh), status))
            async with engine.begin() as conn:
                await bulk_insert(conn, "snapshot_inventory",
                                  ["store_id", "product_id", "dt", "on_hand", "status"],
                                  inv_rows, args.batch)
            totals["snapshot_inventory"] = len(inv_rows)

        elapsed = time.time() - t0
        manifest = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "params": {
                "stores": args.stores, "days": args.days,
                "orders_per_day": args.orders_per_day,
                "lines_per_order": args.lines_per_order,
                "members": args.members, "products": args.products,
                "seed": args.seed,
                "start_date": int(start.strftime("%Y%m%d")),
                "end_date": int(end.strftime("%Y%m%d")),
                "detail_window_days": args.detail_window_days,
            },
            "totals": totals,
            "gmv_total": round(gmv_total, 2),
            "elapsed_sec": round(elapsed, 1),
        }
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        print("\n=== 造数完成 ===")
        for k, v in totals.items():
            print(f"  {k:22s} {v:>12,}")
        print(f"  {'GMV 合计':22s} {gmv_total:>12,.2f}")
        print(f"  用时 {elapsed:.1f}s，manifest: {out / 'manifest.json'}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
