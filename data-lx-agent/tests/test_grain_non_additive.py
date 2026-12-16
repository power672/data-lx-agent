"""grain.yaml 的 non_additive 声明完整性。

要证明的事：14 张表都显式声明了 `non_additive` 字段。

为什么要求「缺失即 FAIL」而不是「缺失按空列表处理」：
两者在程序里必须可区分。若缺失被当作 `[]` 静默接受，那么
新增一张表、忘了声明时——恰好这张表有不可加列——守卫会静默放行，
而这类错**返回的数字看起来是对的**（4.33% 和 95.31% 都像模像样）。
显式声明把「我确认过这里没有不可加列」变成一个必须写下来的动作。
"""

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent.fanout_guard import GRAIN_PATH, load_grain  # noqa: E402


def _raw_tables() -> dict:
    with GRAIN_PATH.open(encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("tables") or {}


def test_all_tables_declared():
    """14 张表都必须有 non_additive 字段（可为空列表），缺失即 FAIL。"""
    tables = _raw_tables()
    assert tables, "grain.yaml 里没有 tables"

    missing = [name for name, spec in tables.items() if "non_additive" not in (spec or {})]
    assert not missing, (
        f"以下表缺少 non_additive 字段：{missing}。"
        f"没有不可加列的表请显式写 `non_additive: []`——"
        f"省略会让守卫无法区分「确认过没有」与「忘了声明」。"
    )


def test_non_additive_is_list():
    """每个 non_additive 必须是列表（空列表也合法）。"""
    for name, spec in _raw_tables().items():
        value = (spec or {}).get("non_additive")
        assert isinstance(value, list), f"{name}.non_additive 应为列表，实际是 {type(value).__name__}"


def test_known_non_additive_columns_declared():
    """确有不可加列的表，声明值必须与实际列名一致。

    snapshot_inventory 的列名按 SHOW COLUMNS 实查为
    store_id / product_id / dt / on_hand / status —— 没有 qty / amount。
    这条断言就是防止有人照着设计稿里的猜测列名写回来。

    dim_store.area_sqm 曾在声明里，2026-12-16 由 C26（坪效）误杀撤下：
    面积在店日粒度下 SUM = ㎡·天，正是「元/㎡/天」的分母，×22 是口径
    需要。这里断言它**必须不在**声明中，防止有人凭直觉写回去。
    """
    grain = load_grain()
    assert grain["fact_target"]["non_additive"] == ["target_gmv"]
    assert grain["snapshot_inventory"]["non_additive"] == ["on_hand"]
    assert grain["dim_store"]["non_additive"] == [], (
        "dim_store.area_sqm 不能声明为不可加：坪效的分母需要 ×22（㎡·天），"
        "收进来会让 C26 误杀，且把 107.69 错改成 2369.24。见 grain.yaml 文件头判据。"
    )


def test_table_count_is_14():
    """表数固定为 14；新增表时这条会红，提醒同步 meta 与文档。"""
    assert len(_raw_tables()) == 14
