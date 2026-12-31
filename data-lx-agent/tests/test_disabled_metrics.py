"""停用指标的自动重开检测（eval-coverage 7.4）

背景：`yoy` / `sssg` / `closure_rate` 因数据缺失被停用（enabled=0）。
只写 `disabled_reason` 不够——数据补齐后没人会记得回来改。
本测试把每个指标的「重开条件」写成可执行 SQL，条件一旦满足即 FAIL，
提醒把 enabled 改回 1。与 `known_fail_review_by` 同构：临时措施必须有
一个机械的回头触发器，不依赖人的记忆。

依赖真实库（meta.metric_info + dw.*），这是刻意的：
桩数据无法证明「数据补齐了没有」，而这条测试的全部意义就是查真实数据。

跳过条件：连不上库时 skip（unit 环境不该因无库而红）。

⚠️ 2026-12-30 · L1 数据升级（`l1-data-upgrade`）后的两档语义：
`yoy` / `sssg` 仍「缺 2025 年数据」，有数据即 FAIL（该重开）；
`closure_rate` 的 L1 已有 **15 家闭店**（`dim_store.close_date` 非 NULL），
停用理由「close_date 全为 NULL」不成立，但**本轮不启用**——启用还缺 4 步
（期内口径 / 期初门店数算法 / 评测用例 / 启用连锁），见 `roadmap/11` 的
closure_rate 待升级项。所以它从「有闭店 → FAIL」降级为
**「有闭店 → 提示 Owner 复核」**（WARNING + 记入复核清单，不阻断），
测试本身保留、判据 SQL 保留。
"""

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.conf.app_config import app_config

# 指标名 → (重开条件的人读描述, 检查 SQL)
# 检查 SQL 返回行数 > 0 即表示「数据已补齐，该重开」
REOPEN_CHECKS = {
    "yoy": (
        "缺 2025 年数据",
        "SELECT COUNT(*) AS n FROM dw.fact_order WHERE date_id < 20260101",
    ),
    "sssg": (
        "缺 2025 年数据",
        "SELECT COUNT(*) AS n FROM dw.fact_order WHERE date_id < 20260101",
    ),
    # L1 已有 15 家闭店 → 这条 SQL 会查到 >0 行。语义是「提示 Owner 复核」
    # 而不是 FAIL（本轮 L1 不启用 closure_rate；见 roadmap/11 待升级项）。
    "closure_rate": (
        "close_date 全为 NULL",
        "SELECT COUNT(*) AS n FROM dw.dim_store WHERE close_date IS NOT NULL",
    ),
}

# 命中重开条件但**本轮决定不启用**的指标：只提示复核，不 FAIL。
# 它们不是「理由失效 → 立刻重开」，而是「数据前提变了 → 该由 Owner 拍板」。
# 判据 SQL 仍要执行（否则这条测试就白写了），结果进 WARNING。
REVIEW_ONLY = {
    "closure_rate": (
        "L1 已有闭店数据；口径 / 评测未验收，暂不启用（见 roadmap/11）"
    ),
}


def _url(cfg):
    return (
        f"mysql+asyncmy://{cfg.user}:{cfg.password}"
        f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
    )


def _scalar(db_cfg, sql):
    """跑一条只读 SQL，返回首行首列。连不上库时 skip。"""

    async def _go():
        engine = create_async_engine(_url(db_cfg), pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql))
                return result.scalar()
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_go())
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"连不上数据库，跳过（{type(exc).__name__}: {str(exc)[:120]}）")


def _disabled_metrics():
    """取 meta 里所有 enabled=0 的指标：(name, disabled_reason)。"""
    rows = _scalar_rows(
        app_config.db_meta,
        "SELECT name, disabled_reason FROM metric_info WHERE enabled = 0 ORDER BY name",
    )
    return rows


def _scalar_rows(db_cfg, sql, params=None):
    async def _go():
        engine = create_async_engine(_url(db_cfg), pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql), params or {})
                return [tuple(r) for r in result.fetchall()]
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_go())
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"连不上数据库，跳过（{type(exc).__name__}: {str(exc)[:120]}）")


def _metric_enabled(name):
    """查单个指标是否 enabled=1；不存在返回 None。"""
    rows = _scalar_rows(
        app_config.db_meta,
        "SELECT enabled FROM metric_info WHERE name = :n",
        {"n": name},
    )
    return rows[0][0] if rows else None


def test_disabled_metrics_still_justified():
    """停用指标的重开条件若已满足 → FAIL，提醒改回 enabled=1。

    逻辑：
      该指标不存在或 enabled=1 → 跳过（不需要检查停用理由）
      enabled=0 → 执行重开条件检查 SQL
        查到 > 0 行：
          · 在 REVIEW_ONLY 里 → WARNING + 记入复核清单（不 FAIL；本轮不启用）
          · 其余            → FAIL（数据已补齐，停用理由不再成立）
        查到 0 行   → OK
    """
    problems = []
    review = []
    checked = []

    for name, (reason, check_sql) in REOPEN_CHECKS.items():
        enabled = _metric_enabled(name)
        if enabled is None:
            continue  # 指标已不存在，无需检查
        if enabled == 1:
            continue  # 已启用的指标不需要停用理由

        n = _scalar(app_config.db_dw_admin, check_sql)
        checked.append(f"{name}(n={n})")
        if n and n > 0:
            if name in REVIEW_ONLY:
                # L1 有闭店 → 前提变了但不启用：只提示复核，不阻断
                review.append(
                    f"{name}：停用理由「{reason}」已不成立（查到 {n} 行），"
                    f"但本轮决定不启用 —— {REVIEW_ONLY[name]}。"
                    f"Owner 复核触发：出现第一个「闭店率」业务问句时。"
                )
                continue
            problems.append(
                f"{name}：停用理由「{reason}」已不成立——"
                f"检查 SQL 查到 {n} 行（{check_sql}）。"
                f"请把 metric_info.enabled 改回 1 并清空 disabled_reason。"
            )

    if review:
        # 不 fail：本轮 L1 不启用（roadmap/11 待升级项已写明 4 个前置步骤）
        print("\n[WARNING] 以下停用指标的数据前提已变，待 Owner 复核：\n  "
              + "\n  ".join(review))

    if problems:
        pytest.fail(
            "以下指标的停用理由已失效，该重开了：\n  " + "\n  ".join(problems)
        )

    # 至少检查了一个，否则这条测试是空跑（例如三个指标全被启用）
    if not checked:
        pytest.skip("三个目标指标均非停用状态，无需检查")


def test_disabled_metrics_have_reason():
    """所有 enabled=0 的指标，disabled_reason 必须非空。"""
    rows = _disabled_metrics()
    if not rows:
        pytest.skip("当前没有停用指标")

    missing = [name for name, reason in rows if not (reason or "").strip()]
    assert not missing, (
        f"以下停用指标缺 disabled_reason：{missing}。"
        f"停用必须写明理由，否则无法判断何时该重开。"
    )
