"""meta 库（元数据中心）数据访问层

负责 meta 数据库中 4 张元数据表的读写，以及幂等清空（truncate_all）。
清空时按外键依赖顺序：先删关联表 column_metric，再删主表。
"""

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.mysql.meta.models import (
    ColumnInfoMySQL,
    ColumnMetricMySQL,
    MetricInfoMySQL,
    TableInfoMySQL,
)


class MetaMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ 写入 ============

    async def save_table_infos(self, table_infos: list[TableInfoMySQL]):
        self.session.add_all(table_infos)

    async def save_column_infos(self, column_infos: list[ColumnInfoMySQL]):
        self.session.add_all(column_infos)

    async def save_metric_infos(self, metric_infos: list[MetricInfoMySQL]):
        self.session.add_all(metric_infos)

    async def save_column_metric_infos(self, column_metric_infos: list[ColumnMetricMySQL]):
        self.session.add_all(column_metric_infos)

    # ============ 幂等清空 ============

    async def truncate_all(self):
        """清空 4 张元数据表（供同步脚本幂等重建）。

        按外键依赖顺序删除，避免违反外键约束：
        先删关联表 column_metric，再删 column_info / metric_info / table_info。
        调用方需在事务上下文（async with session.begin()）中执行以保证原子性。
        """
        # 1. 先删关联表 column_metric（引用 column_info 和 metric_info）
        await self.session.execute(delete(ColumnMetricMySQL))
        # 2. 再删主表：column_info（引用 table_info）、metric_info、table_info
        await self.session.execute(delete(ColumnInfoMySQL))
        await self.session.execute(delete(MetricInfoMySQL))
        await self.session.execute(delete(TableInfoMySQL))

    # ============ 查询 ============

    async def get_column_info_by_id(self, relevant_column: str) -> ColumnInfoMySQL:
        """根据字段 id（表名.字段名）查询 column_info。"""
        return await self.session.get(ColumnInfoMySQL, relevant_column)

    async def get_key_column_by_table_id(self, table_id: str) -> list[ColumnInfoMySQL]:
        """根据表 id 查询该表的主键与外键字段。"""
        sql = """
            select *
            from column_info
            where table_id = :table_id
            and role in ('primary_key', 'foreign_key')
        """
        query = select(ColumnInfoMySQL).from_statement(text(sql))
        result = await self.session.execute(query, {"table_id": table_id})
        return result.scalars().fetchall()

    async def get_table_info_by_id(self, table_id: str) -> TableInfoMySQL:
        """根据表 id 查询表信息。"""
        return await self.session.get(TableInfoMySQL, table_id)

    async def get_metric_visible_roles(
        self, metric_names: list[str]
    ) -> dict[str, str | None]:
        """按指标名称批量查 visible_roles（M1b-2 指标级可见性）。

        返回 {指标名: visible_roles 原值}；未命中的指标不出现在结果里。
        visible_roles 是逗号分隔的角色名，NULL 或空串表示全部可见。
        """
        if not metric_names:
            return {}
        stmt = select(MetricInfoMySQL.name, MetricInfoMySQL.visible_roles).where(
            MetricInfoMySQL.name.in_(metric_names)
        )
        result = await self.session.execute(stmt)
        return {row[0]: row[1] for row in result.fetchall()}
