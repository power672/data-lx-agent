"""只读校验：conf/meta_config_chain.yaml 与 dw 实际结构是否一致

校验项：
1. YAML 里的每张表、每个字段是否真实存在于 dw（information_schema.columns）
2. 指标的 relevant_columns 引用是否都落在 YAML 字段清单内，且在库里存在
3. 指标计数：总数 / 启用 / 停用 / 停用项缺 disabled_reason 数

只读：不对数据库做任何写操作。
退出码：0 = 全部通过；1 = 存在缺失项或计数不符。
"""

import argparse
import asyncio
import sys
from pathlib import Path

import yaml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.conf.app_config import app_config  # noqa: E402

YAML_PATH = ROOT / "conf" / "meta_config_chain.yaml"


def load_yaml() -> dict:
    with YAML_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


async def fetch_schema(database: str) -> dict[str, set[str]]:
    cfg = app_config.db_dw
    url = (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{database}?charset=utf8mb4"
    )
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = :db"
                ),
                {"db": database},
            )
            schema: dict[str, set[str]] = {}
            for table_name, column_name in result.fetchall():
                schema.setdefault(table_name, set()).add(column_name)
            return schema
    finally:
        await engine.dispose()


async def main(argv: list[str] | None = None) -> int:
    # 只为让 `--help` 生效：本脚本不接受任何选项，但需要一个 parser 才能
    # 响应 -h/--help。没有它时，`tools.py meta --help` 会被静默丢弃、
    # 转而直接跑一遍校验——用户要看用法却拿到校验结果。
    parser = argparse.ArgumentParser(
        prog="check_meta_yaml.py",
        description="元数据 YAML 与 dw 表结构一致性校验（无参数）",
    )
    parser.parse_args(argv)

    data = load_yaml()
    tables = data.get("tables") or []
    metrics = data.get("metrics") or []

    yaml_schema = {
        t["name"]: {c["name"] for c in (t.get("columns") or [])} for t in tables
    }
    field_total = sum(len(cols) for cols in yaml_schema.values())

    db_schema = await fetch_schema(app_config.db_dw.database)

    missing: list[str] = []
    for table_name, columns in yaml_schema.items():
        if table_name not in db_schema:
            missing.append(f"表缺失：{table_name}")
            continue
        for column_name in sorted(columns):
            if column_name not in db_schema[table_name]:
                missing.append(f"字段缺失：{table_name}.{column_name}")

    ref_total = 0
    dangling: list[str] = []
    for metric in metrics:
        for ref in metric.get("relevant_columns") or []:
            ref_total += 1
            if "." not in ref:
                missing.append(f"引用格式错误：{metric['name']} -> {ref}")
                continue
            table_name, column_name = ref.split(".", 1)
            if table_name not in yaml_schema:
                if table_name not in dangling:
                    dangling.append(table_name)
            elif column_name not in yaml_schema[table_name]:
                missing.append(f"引用字段不在 YAML：{metric['name']} -> {ref}")
            elif column_name not in db_schema.get(table_name, set()):
                missing.append(f"引用字段不在库：{metric['name']} -> {ref}")

    enabled = [m for m in metrics if m.get("enabled", True) is not False]
    disabled = [m for m in metrics if m.get("enabled") is False]
    disabled_no_reason = [m["name"] for m in disabled if not m.get("disabled_reason")]

    print(f"[check] 配置文件 = {YAML_PATH}")
    print(f"[check] 表数 = {len(tables)}")
    print(f"[check] 字段总数 = {field_total}")
    print(f"[check] 指标数 = {len(metrics)}（启用 {len(enabled)} / 停用 {len(disabled)}）")
    print(f"[check] 停用项缺 disabled_reason = {len(disabled_no_reason)}")
    if disabled_no_reason:
        print(f"[check]   缺原因的停用项：{', '.join(disabled_no_reason)}")
    print(f"[check] relevant_columns 引用字段数 = {ref_total}")
    print(f"[check] 缺失项 = {len(missing)}")
    for item in missing:
        print(f"[check]   - {item}")
    print(f"[check] 悬空表引用 = {len(dangling)}")
    for table_name in dangling:
        print(f"[check]   - 悬空表引用：{table_name}")
    ok = not missing and not dangling
    print(f"[check] 结果：{'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
