"""异常阈值声明加载（anomaly map，M4 第 4 步）。

与 conf/dimension.yaml、conf/grain.yaml 同一模式：独立配置文件 +
`@lru_cache(maxsize=1)` 加载器 + `_ROOT = Path(__file__).resolve().parents[2]`。

为什么阈值是声明而不是常量/库里的一行：
  1. 写死在代码里 → 用户改不了，改一次要发一次版。
  2. 进 meta 库 → `truncate_all` 硬编码清 4 张表，重建知识库就没了；
     阈值是**人的运营判断**，不是知识库能重建出来的产物。
  3. 从数据算（mean − kσ）→ 样本一变阈值就变，同一句话 12 月和 1 月
     问出不同答案，不可复现，评测 gold 无从写起。

调用方：
  - 运行期：`threshold_for("wow_drop")` → `plan_analysis` 用它生成异常 SQL
  - 评测期：`threshold_for("wow_drop")` → `run_eval` 的同源校验与用例里
    写死的期望值比对，不一致直接 FAIL（见 `_check_declared_threshold`）

⚠️ 阈值本身「定得对不对」无法机械校验（这是 roadmap/11 的待升级项）。
本模块只保证「代码/用例/配置三者读的是同一个数」，不保证这个数业务上最优。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

# app/agent/anomaly_map.py -> data-lx-agent/
_ROOT = Path(__file__).resolve().parents[2]
ANOMALY_PATH = _ROOT / "conf" / "anomaly.yaml"


class AnomalyDeclarationError(ValueError):
    """阈值声明写错（缺字段、类型不符、引用了未启用的条目）。

    刻意用异常而非警告，与 DimensionDeclarationError 同理：
    阈值读错会让整条异常链默默标错人，而错的行看起来完全合法
    （就是一张「本周跌了的门店」清单），比报错难发现得多。
    """


@lru_cache(maxsize=1)
def load_anomaly_thresholds() -> dict:
    """读取 conf/anomaly.yaml，返回规范化后的声明。

    返回结构：
        {
          "version": int,
          "thresholds": [ {name, metric, description, granularity, operator,
                           value, basis, min_abs_impact, owner, enabled}, ... ],
        }

    模块级缓存：声明在进程生命周期内不变，每条 SQL 都读文件没必要。
    测试要换内容时调 `load_anomaly_thresholds.cache_clear()`。
    """
    with ANOMALY_PATH.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    items: list[dict] = []
    for spec in raw.get("thresholds") or []:
        spec = spec or {}
        name = str(spec.get("name") or "").strip()
        if not name:
            raise AnomalyDeclarationError("conf/anomaly.yaml 有一条阈值缺 name")

        if "value" not in spec:
            raise AnomalyDeclarationError(f"阈值「{name}」缺 value（没有阈值就不是阈值）")
        try:
            value = float(spec["value"])
        except (TypeError, ValueError) as exc:
            raise AnomalyDeclarationError(
                f"阈值「{name}」的 value 必须是数字，实际是 {spec['value']!r}"
            ) from exc

        # 方向只收这两个。写成 "＞" 或 ">=" 要能立刻说清是哪种，
        # 而不是让生成的 SQL 里出现一个看不懂的比较符。
        operator = str(spec.get("operator") or "≤").strip()
        if operator in ("<=", "≤"):
            operator = "≤"
        elif operator in (">=", "≥"):
            operator = "≥"
        else:
            raise AnomalyDeclarationError(
                f"阈值「{name}」的 operator 只支持 ≤ / ≥，实际是 {operator!r}"
            )

        min_abs = spec.get("min_abs_impact", 0) or 0
        try:
            min_abs = float(min_abs)
        except (TypeError, ValueError) as exc:
            raise AnomalyDeclarationError(
                f"阈值「{name}」的 min_abs_impact 必须是数字，实际是 {min_abs!r}"
            ) from exc

        # 组内最少店数（M4 第 5 步）。
        # 默认 0 而不是 5：wow_drop 这类**时序**阈值没有「分组」概念，
        # 给它塞一个 5 会让读的人以为它也在按组筛。只有截面类阈值
        # （outlier_z）才需要它，由声明里显式写出。
        # 类型上必须是**正整数**：0.5 家店没有意义，负数更不成立。
        min_group = spec.get("min_group_size", 0) or 0
        try:
            min_group = int(min_group)
        except (TypeError, ValueError) as exc:
            raise AnomalyDeclarationError(
                f"阈值「{name}」的 min_group_size 必须是整数，实际是 {spec.get('min_group_size')!r}"
            ) from exc
        if min_group < 0:
            raise AnomalyDeclarationError(
                f"阈值「{name}」的 min_group_size 不能为负，实际是 {min_group}"
            )

        items.append(
            {
                "name": name,
                "metric": str(spec.get("metric") or ""),
                "description": str(spec.get("description") or "").strip(),
                "granularity": str(spec.get("granularity") or ""),
                "operator": operator,
                "value": value,
                "basis": str(spec.get("basis") or "").strip(),
                "min_abs_impact": min_abs,
                "min_group_size": min_group,
                "owner": str(spec.get("owner") or "").strip(),
                "enabled": bool(spec.get("enabled", True)),
            }
        )

    if not items:
        raise AnomalyDeclarationError("conf/anomaly.yaml 未声明任何阈值")

    return {"version": int(raw.get("version") or 1), "thresholds": items}


def threshold_for(name: str) -> dict:
    """按名字取一条**已启用**的阈值声明；取不到或未启用即抛。

    未启用也算错：调用方已经明确按名字要这一条，返回一个 enabled=False
    的条目等于让它自己再判一次，判断散在两处迟早漂。
    """
    for t in load_anomaly_thresholds()["thresholds"]:
        if t["name"] == name:
            if not t["enabled"]:
                raise AnomalyDeclarationError(
                    f"阈值「{name}」已在 conf/anomaly.yaml 里标为 enabled: false，"
                    "调用方不应再按名字取用"
                )
            return dict(t)
    raise AnomalyDeclarationError(
        f"conf/anomaly.yaml 里没有名为「{name}」的阈值，"
        f"现有：{[t['name'] for t in load_anomaly_thresholds()['thresholds']]}"
    )
