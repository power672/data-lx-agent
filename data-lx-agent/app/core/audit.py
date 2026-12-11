"""审计日志（M1b-1，tasks 4.1）

只往日志写一行 JSON，**不建表、不落 SQL 原文**。
chat 库当前限定两张表（conversation / turn），加表要走基线变更，
故审计先以结构化日志形式落地，供采集端按 `[AUDIT]` 前缀抓取。

铁律：审计失败不得影响查询——任何异常都在本模块内吞掉，只留 warning。
"""

import hashlib
import json
from datetime import datetime

from app.core.log import logger

# 日志行前缀：采集端按它切分，避免与普通业务日志混淆
AUDIT_PREFIX = "[AUDIT] "


def _sql_hash(sql: str | None) -> str | None:
    """SQL 原文 → 12 位 sha1 摘要；空 SQL 返回 None（不落原文）。"""
    if not sql:
        return None
    return hashlib.sha1(sql.encode("utf-8")).hexdigest()[:12]


def audit(
    *,
    user_id: str,
    role: str,
    store_count: int,
    sql: str | None,
    outcome: str,
    rejected_reason: str | None = None,
    duration_ms: int | None = None,
) -> None:
    """输出一条单行 JSON 审计记录。

    outcome: "ok" / "rejected"
    rejected_reason: no_token / invalid_token / scope_resolve_failed /
                     inject_failed / scope_disjoint / None
    """
    try:
        record = {
            "ts": datetime.now().isoformat(timespec="milliseconds"),
            "user_id": user_id,
            "role": role,
            "store_count": store_count,
            "sql_hash": _sql_hash(sql),
            "outcome": outcome,
            "rejected_reason": rejected_reason,
            "duration_ms": duration_ms,
        }
        logger.info(AUDIT_PREFIX + json.dumps(record, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        # 审计是旁路：写失败只告警，绝不向上抛
        logger.warning("审计日志写入失败（已忽略）：{}", e)