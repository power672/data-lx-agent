"""M0-4：造数对账（行数 / GMV / 汇总层一致性）

校验三件事：
1. 每张表行数与 manifest.json 一致（防灌数丢行）
2. 明细、门店日汇总、周/月汇总的 GMV 总额一致（三层可互相对上）
3. 明细分品类汇总与 dws_store_cate_day 一致

用法：
    uv run python -m app.scripts.check_seed_data --manifest data/chain_l0/manifest.json
"""

import argparse
import asyncio
import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# manifest 里有、但库里不一定有（按需生成）的表
OPTIONAL_TABLES = {"snapshot_inventory"}
# 只做行数校验、不参与 GMV 对账的表
NO_GMV_TABLES = {"dim_org", "dim_store", "dim_product", "dim_member", "dim_date",
                 "dim_channel", "fact_target", "snapshot_inventory"}

REL_TOL = 1e-4  # 相对误差容差（浮点求和的正常误差远小于此）


def _rel(a: float, b: float) -> float:
    base = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / base


async def main():
    parser = argparse.ArgumentParser(description="造数对账")
    parser.add_argument("--manifest", default="data/chain_l0/manifest.json")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        raise SystemExit(f"找不到 manifest：{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    totals = manifest.get("totals", {})

    cfg = app_config.db_dw_admin
    url = (f"mysql+asyncmy://{cfg.user}:{cfg.password}"
           f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4")
    engine = create_async_engine(url, pool_pre_ping=True)

    failures: list[str] = []
    try:
        async with engine.connect() as conn:
            async def scalar(sql: str):
                return (await conn.execute(text(sql))).scalar()

            print(f"manifest: {manifest_path}")
            print(f"参数: {json.dumps(manifest.get('params', {}), ensure_ascii=False)}")
            print(f"\n{'表':22s}{'库内行数':>14s}{'manifest':>14s}  结果")
            print("-" * 62)

            # 1) 行数对账
            for table, expect in totals.items():
                try:
                    actual = int(await scalar(f"SELECT COUNT(*) FROM {table}") or 0)
                except Exception as e:
                    if table in OPTIONAL_TABLES:
                        print(f"{table:22s}{'（未生成）':>14s}{expect:>14,}  SKIP")
                        continue
                    failures.append(f"{table}: 查询失败 {e}")
                    continue
                if expect is None:
                    continue
                ok = actual == int(expect)
                print(f"{table:22s}{actual:>14,}{int(expect):>14,}  {'OK' if ok else 'MISMATCH'}")
                if not ok:
                    failures.append(f"{table}: 库内 {actual:,} ≠ manifest {int(expect):,}")

            # 2) GMV 三层对账
            gmv_line = float(await scalar("SELECT COALESCE(SUM(amount),0) FROM fact_order_line") or 0)
            gmv_order = float(await scalar("SELECT COALESCE(SUM(order_amount),0) FROM fact_order") or 0)
            gmv_dws = float(await scalar("SELECT COALESCE(SUM(gmv),0) FROM dws_store_day") or 0)
            gmv_week = float(await scalar("SELECT COALESCE(SUM(gmv),0) FROM ads_store_week") or 0)
            gmv_month = float(await scalar("SELECT COALESCE(SUM(gmv),0) FROM ads_store_month") or 0)

            print(f"\n{'GMV 口径':22s}{'金额':>18s}")
            print("-" * 42)
            for name, val in [("订单行明细", gmv_line), ("订单头", gmv_order),
                              ("门店×日汇总", gmv_dws), ("门店×周汇总", gmv_week),
                              ("门店×月汇总", gmv_month)]:
                print(f"{name:22s}{val:>18,.2f}")

            base = gmv_order
            for name, val in [("明细", gmv_line), ("日汇总", gmv_dws),
                              ("周汇总", gmv_week), ("月汇总", gmv_month)]:
                if _rel(base, val) > REL_TOL:
                    failures.append(f"GMV 不一致（{name} vs 订单头）：{val:,.2f} vs {base:,.2f}")

            # manifest 里的生成端 GMV（可能含明细窗口外的数据，只在窗口=全量时对账）
            man_gmv = float(manifest.get("gmv_total", 0) or 0)
            window = int(manifest.get("params", {}).get("detail_window_days", 0) or 0)
            if window == 0 and man_gmv and _rel(man_gmv, gmv_order) > REL_TOL:
                failures.append(f"生成端 GMV 与库内不一致：{man_gmv:,.2f} vs {gmv_order:,.2f}")

            # 3) 品类汇总对账
            cate_line = {r[0]: float(r[1]) for r in (await conn.execute(text(
                "SELECT category_l1, COALESCE(SUM(amount),0) FROM fact_order_line "
                "GROUP BY category_l1"))).fetchall()}
            cate_dws = {r[0]: float(r[1]) for r in (await conn.execute(text(
                "SELECT category_l1, COALESCE(SUM(gmv),0) FROM dws_store_cate_day "
                "GROUP BY category_l1"))).fetchall()}
            bad = [c for c in cate_line if _rel(cate_line[c], cate_dws.get(c, 0)) > REL_TOL]
            print(f"\n品类对账：明细 {len(cate_line)} 类 / 汇总 {len(cate_dws)} 类，"
                  f"{'OK' if not bad else 'MISMATCH: ' + ','.join(bad)}")
            if bad:
                failures.append(f"品类 GMV 不一致：{', '.join(bad)}")

    finally:
        await engine.dispose()

    print("\n" + "=" * 42)
    if failures:
        print(f"对账失败（{len(failures)} 项）：")
        for f in failures:
            print("  ✗", f)
        raise SystemExit(1)
    print("对账通过 ✓")


if __name__ == "__main__":
    asyncio.run(main())
