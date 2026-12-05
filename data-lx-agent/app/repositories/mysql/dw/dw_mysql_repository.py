"""dw 库（模拟数据仓库）数据访问层（只读）

负责从 dw 库读取表结构（字段类型）与字段示例值，供元数据知识库构建使用。
约束 A3：dw 库只读，本 repository 仅提供查询方法。
"""

import re

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log import logger

# 字段类型最简形式正则：提取 "VARCHAR(30)"、"INTEGER"、"FLOAT" 等主体，
# 去掉 MySQL inspect 反射时附加的 COLLATE / 字符集等冗余后缀。
_TYPE_PATTERN = re.compile(r"^(\w+(?:\([^)]*\))?)")


class DWMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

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
        result = await self.session.execute(text(sql))
        return result.scalars().fetchall()

    async def get_db_info(self) -> dict[str, str]:
        """查询数据库环境信息（版本 + 方言），供 add_extra_context 节点使用。"""
        version = (await self.session.execute(text("select version()"))).scalar()
        dialect = self.session.bind.dialect.name
        return {"version": str(version), "dialect": dialect}

    async def validate_sql(self, sql: str):
        """用 EXPLAIN 预演 SQL，校验语法/对象/权限合法性。

        不真正执行查询，只返回执行计划；SQL 非法时抛出异常。
        """
        result = await self.session.execute(text(f"explain {sql}"))
        # 消费游标，避免 EXPLAIN 执行计划泄漏到日志
        result.fetchall()

    async def execute_sql(self, sql: str) -> list[dict]:
        """执行只读 SQL，返回 list[dict] 形式的结果集。"""
        result = await self.session.execute(text(sql))
        return [dict(row) for row in result.mappings().fetchall()]
