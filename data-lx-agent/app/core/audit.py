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
    thread_id: str | None = None,
    thread_owner: str | None = None,
    previous_owner: str | None = None,
    result_warnings: list[dict] | None = None,
    degraded: str | None = None,
) -> None:
    """输出一条单行 JSON 审计记录。

    outcome: "ok" / "rejected" / "claim"
    rejected_reason: no_token / invalid_token / scope_resolve_failed /
                     inject_failed / scope_disjoint / not_owner / None

    M1b-3 新增 thread_id 与 thread_owner：归属决策必须可追溯——
    事后要能回答「谁访问了谁的会话」。

    outcome="claim" 是管理动作（会话认领/转移），previous_owner 记变更前的
    归属（原本无主时为 None）。注意这三个字段**不构成合规级证据**：
    执行者由调用方自报，且日志不落库、可被篡改。判断标准与升级触发条件见
    openspec/changes/session-ownership/design.md §7。

    result-invariants 新增 result_warnings：结果层不变量（result_invariants.py）
    命中的清单，元素是 {"code","message","evidence"}。**它只是附带信息，
    不参与 outcome 判定**——命中的可能是「单分组占比恰为 100%」这种合法答案，
    把 outcome 改成 suspicious 会让合法查询在审计里显形为异常。

    llm-node-timeouts 新增 degraded：降级原因码（当前唯一取值
    "filter_table_timeout"）。**同样不改 outcome**——降级不是失败：这一轮
    filter_table 超时后选择「不剪表」继续跑，结果是正常的，只是比最优路径
    多带了几张候选表。若把 outcome 改成 degraded/failed，那些本来正确的答案
    会在审计里被错记成异常，正是 eval-contract「工具故障 MUST NOT 伪装成
    被测对象失败」要防的事。它单独成字段，供评测计 DEGRADED 与事后统计。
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
            "thread_id": thread_id,
            "thread_owner": thread_owner,
            "previous_owner": previous_owner,
            # 未命中时写 None 而不是省略键：采集端不必区分「没这个字段」和
            # 「字段为空」，按列取用即可。
            "result_warnings": result_warnings or None,
            "degraded": degraded or None,
        }
        logger.info(AUDIT_PREFIX + json.dumps(record, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        # 审计是旁路：写失败只告警，绝不向上抛
        logger.warning("审计日志写入失败（已忽略）：{}", e)