"""dw 库（模拟数据仓库）数据访问层（只读）

负责从 dw 库读取表结构（字段类型）与字段示例值，供元数据知识库构建使用。
约束 A3：dw 库只读，本 repository 仅提供查询方法。
"""

import re
from contextlib import asynccontextmanager

from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, PendingRollbackError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log import logger

# 字段类型最简形式正则：提取 "VARCHAR(30)"、"INTEGER"、"FLOAT" 等主体，
# 去掉 MySQL inspect 反射时附加的 COLLATE / 字符集等冗余后缀。
_TYPE_PATTERN = re.compile(r"^(\w+(?:\([^)]*\))?)")

# 连接层故障：这些异常一旦发生，当前连接/会话就进入「需要先回滚才能继续」的状态。
# 不在这里恢复的话，后续每条查询都会继续抛 PendingRollbackError —— 2026-12-29
# 评测实测正是这样把第三轮从 78.0% 拖到 2.4%（见 eval-session-lifecycle 的 proposal）。
_CONN_ERRORS = (PendingRollbackError, DBAPIError)


async def _heal_after_conn_error(session: AsyncSession, exc: BaseException) -> None:
    """连接层异常发生后，尽力把 session 回滚回可用状态。

    三条纪律：

    1. **尽力恢复**：`rollback()` 成功后，同一个 session 还能继续服务下一条查询。
    2. **回滚失败不抛**：那时连接已真断，`rollback()` 自己也会失败。若把它的异常
       抛出去，会用「rollback 失败」盖掉真正的根因（比如 `Lost connection`），
       排障时看到的第一个异常就变成了错的。所以只记 WARNING。
    3. **不静默重试**：本函数只恢复状态，不重跑查询。重试会把「连接断了」
       伪装成「查询结果异常」，正是本次要消灭的那类问题。
    """
    try:
        await session.rollback()
        logger.warning("连接层异常，已 rollback 恢复会话（原始异常仍会上抛）：{}", exc)
    except Exception as rb_exc:  # noqa: BLE001 —— 连接真断时 rollback 必然失败
        logger.warning(
            "连接层异常，且 rollback 失败（连接可能已断开），按原异常上抛：{}；rollback 错：{}",
            exc,
            rb_exc,
        )


# 单条查询的服务端超时（毫秒）。MySQL 8 的 max_execution_time 只对 SELECT 生效，
# 超限时服务端主动中止并抛 3024 (ER_QUERY_TIMEOUT)，不会留下仍在跑的查询。
# 60 秒依据：合法业务查询实测 24~30 秒（C02 品类占比），30 秒会误杀；
# 超时的职责是兜底失控查询，不是卡性能。
STATEMENT_TIMEOUT_MS = 60_000


class DWMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        self._timeout_set = False

    @asynccontextmanager
    async def _guard(self):
        """连接层异常的兜底作用域：先尽力回滚恢复，再把原始异常上抛。

        用法：把**真正碰数据库**的语句包进 `async with self._guard():`。
        只包执行语句，不要把「参数校验」「结果整形」也包进去——那些地方抛的
        异常不是连接问题，走了回滚反而掩盖真正的错。

        为什么必须先回滚再上抛：不回滚的话 session 停留在 PendingRollback，
        后续每条查询都会继续抛 `PendingRollbackError`，一次断连会连锁污染
        剩下全部用例（这正是 2026-12-29 评测第三轮崩塌的机制）。
        """
        try:
            yield
        except _CONN_ERRORS as exc:
            await _heal_after_conn_error(self.session, exc)
            raise

    @staticmethod
    def _simplify_type(raw_type: str) -> str:
        """裁剪字段类型为最简形式。

        例：'VARCHAR(30) COLLATE "utf8mb4_general_ci"' -> 'VARCHAR(30)'
            'INTEGER' -> 'INTEGER'
            'FLOAT' -> 'FLOAT'
        """
        match = _TYPE_PATTERN.match(raw_type.strip())
        return match.group(1) if match else raw_type.strip()

    async def get_column_types(self, table_name: str) -> dict[str, str]:
        """获取指定表的全部字段名 → 数据类型（最简形式）映射。

        使用 SQLAlchemy 的 inspect 反射表结构（而非解析 SHOW COLUMNS 字符串结果），
        并将类型裁剪为最简形式，避免把 COLLATE 等字符存入 column_info.type。
        """
        def _reflect():
            inspector = inspect(self.session.sync_session.bind)
            columns = inspector.get_columns(table_name)
            return {col["name"]: self._simplify_type(str(col["type"])) for col in columns}

        column_types = await self.session.run_sync(lambda _: _reflect())
        logger.debug("读取表 {} 字段类型：{}", table_name, column_types)
        return column_types

    async def get_column_values(
        self, table_name: str, column_name: str, limit: int = 100
    ) -> list[str]:
        """获取指定字段的去重示例值（LIMIT 限制行数，保护性能）。

        约束 K2：默认 limit=100，示例值样本足够丰富，避免大模型产生偏差。
        """
        sql = f"select distinct {column_name} from {table_name} limit {limit}"
        async with self._guard():
            result = await self.session.execute(text(sql))
            return result.scalars().fetchall()

    async def get_db_info(self) -> dict[str, str]:
        """查询数据库环境信息（版本 + 方言），供 add_extra_context 节点使用。"""
        async with self._guard():
            version = (await self.session.execute(text("select version()"))).scalar()
        dialect = self.session.bind.dialect.name
        return {"version": str(version), "dialect": dialect}

    async def _ensure_statement_timeout(self) -> None:
        """为当前连接设置服务端查询超时（每个会话设一次）。

        选型说明（方案 a，非 asyncio.wait_for）：
        - max_execution_time 由服务端执行，超时后 MySQL 主动中止语句并抛 3024，
          连接可继续复用；asyncio.wait_for 只是客户端放弃等待，服务端查询仍在跑，
          会持续占用连接与 IO，反而放大雪崩风险。
        - 该变量只作用于 SELECT，与本项目「只读」约束一致。
        - 已知特例：SELECT SLEEP(n) 被中断时不抛错，而是返回 1；
          这是 SLEEP 的实现细节，真实慢查询会正常抛 3024（已实测）。
        """
        if self._timeout_set:
            return
        async with self._guard():
            await self.session.execute(
                text(f"SET SESSION max_execution_time = {STATEMENT_TIMEOUT_MS}")
            )
        self._timeout_set = True

    async def validate_sql(self, sql: str):
        """用 EXPLAIN 预演 SQL，校验语法/对象/权限合法性。

        不真正执行查询，只返回执行计划；SQL 非法时抛出异常。
        """
        async with self._guard():
            result = await self.session.execute(text(f"explain {sql}"))
            # 消费游标，避免 EXPLAIN 执行计划泄漏到日志
            result.fetchall()

    async def execute_sql(self, sql: str) -> list[dict]:
        """执行只读 SQL，返回 list[dict] 形式的结果集。

        执行前确保会话已设置 max_execution_time，超限时抛出 OperationalError(3024)，
        由 QueryService 兜底转成 error 事件（不返回 HTTP 500）。
        """
        await self._ensure_statement_timeout()
        async with self._guard():
            result = await self.session.execute(text(sql))
            return [dict(row) for row in result.mappings().fetchall()]

    async def fetch_store_ids(self, org_paths: list[str]) -> list[str]:
        """按组织路径前缀查询可见门店 ID（M1b-1）。

        用参数化绑定，不把 org_paths 拼进 SQL 文本。
        返回去重后的 store_id（dw.dim_store.store_id 为 varchar，形如 S00001），升序。
        """
        if not org_paths:
            return []
        await self._ensure_statement_timeout()
        conditions = " OR ".join(f"o.path LIKE :p{i}" for i in range(len(org_paths)))
        sql = (
            "SELECT DISTINCT s.store_id "
            "FROM dw.dim_org o JOIN dw.dim_store s ON s.org_id = o.org_id "
            f"WHERE {conditions} ORDER BY s.store_id"
        )
        params = {f"p{i}": f"{p}%" for i, p in enumerate(org_paths)}
        async with self._guard():
            result = await self.session.execute(text(sql), params)
            return sorted({str(row[0]) for row in result.fetchall()})

    async def fetch_data_bounds(self) -> dict[str, str | None]:
        """查询 dw 全库的数据边界（最早/最晚有数据的日期），用于判断"能不能比"。

        背景（2026-12-18）：`dim_date` 里的日期范围 ≠ 事实表里有数据。
        实测 `dim_date` 覆盖到 20261208，但 `ads_store_month` 查 `'2026-10'`
        返回 `None` 而非 0 —— 链路里没有任何东西能区分
        "这个窗口是 0" 与 "这个窗口不存在"，模型会把不存在当 0 做减法。

        取三个来源的最小/最大值：
        - `dws_store_day.date_id`：明细日汇总，覆盖最广
        - `fact_order.date_id`：订单事实
        - `dim_date.date_id`：日历维度（兜底，日历本身可能超前于事实）

        ⚠️ 三表的日期列**都叫 `date_id`**（INT yyyyMMdd），不是 `stat_date` /
        `order_date`——2026-12-19 实测确认，写错列名会静默退化成只剩 dim_date 一个来源。

        返回 {'min': 'yyyyMMdd', 'max': 'yyyyMMdd'}（字符串，便于直接比大小，
        与 `TimeRangeState.start/end` 的整数口径用 `int()` 对齐），
        三者皆空时返回 {'min': None, 'max': None}。

        缓存：边界是**缓慢变化的**（每天最多推进一天），而本方法每个请求
        都可能被调到。首次调用查询后缓存整个进程生命周期，不做过期
        —— 见 `_bounds_cache`。
        """
        if _bounds_cache["value"] is not None:
            return _bounds_cache["value"]

        await self._ensure_statement_timeout()
        mins: list[str] = []
        maxs: list[str] = []
        for table in ("dw.dws_store_day", "dw.fact_order", "dw.dim_date"):
            col = "date_id"
            try:
                async with self._guard():
                    row = (
                        await self.session.execute(
                            text(f"SELECT MIN({col}), MAX({col}) FROM {table}")
                        )
                    ).fetchone()
            except _CONN_ERRORS:
                # 连接层故障不在这里兜——本方法对「表缺失/无权限」是容错的，
                # 但对「连接断了」必须上抛：吞掉它会让调用方拿着一个坏掉的
                # session 继续跑，正是本次要消灭的连锁失败。
                raise
            except Exception as exc:  # 表缺失/无权限不应让整个节点失败
                logger.warning("读取数据边界失败：{}.{} -> {}", table, col, exc)
                continue
            if not row or row[0] is None or row[1] is None:
                continue
            lo, hi = row[0], row[1]
            # date_id 是 INT(yyyyMMdd)，个别表若是 DATE 则格式化——统一成 yyyyMMdd 字符串
            mins.append(str(lo) if not hasattr(lo, "strftime") else lo.strftime("%Y%m%d"))
            maxs.append(str(hi) if not hasattr(hi, "strftime") else hi.strftime("%Y%m%d"))

        bounds = {
            "min": min(mins) if mins else None,
            "max": max(maxs) if maxs else None,
        }
        _bounds_cache["value"] = bounds
        logger.info("数据边界：{} ~ {}", bounds["min"], bounds["max"])
        return bounds

    async def fetch_month_rows(self, month_key: str) -> int | None:
        """返回某个 `'YYYY-MM'` 在月度汇总额里的行数；表不可用时返回 None。

        用于精确判"这个月有没有数据"——`MIN/MAX` 只能给出整体边界，
        落在边界内但中间缺月的窗口（实测 `2026-10` 就是这种）必须按月探。
        """
        await self._ensure_statement_timeout()
        try:
            async with self._guard():
                row = (
                    await self.session.execute(
                        text("SELECT COUNT(*) FROM dw.ads_store_month WHERE month_key = :mk"),
                        {"mk": month_key},
                    )
                ).fetchone()
        except _CONN_ERRORS:
            # 同 fetch_data_bounds：连接层故障必须上抛，不能被「表不可用」的
            # 容错路径吞掉，否则坏 session 会被继续使用。
            raise
        except Exception as exc:
            logger.warning("读取月度行数失败：{} -> {}", month_key, exc)
            return None
        return int(row[0]) if row else None


# 数据边界进程级缓存（见 `fetch_data_bounds` 的 docstring：边界每天最多推进一天，
# 无需过期；进程重启即失效）。放模块级而非实例级，因为 repository 每请求新建。
_bounds_cache: dict[str, dict | None] = {"value": None}
