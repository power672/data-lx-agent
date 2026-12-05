"""灵犀智能体运行时上下文定义（约束 L2：依赖注入）

Context = 图运行过程中不变的「固定依赖」（repository、客户端等），
通过 runtime.context 注入节点，节点不直接实例化客户端单例。

对文档的改进：将 llm 纳入 context，便于 Mock LLM 测试（无需 monkeypatch）。
"""

from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_huggingface import HuggingFaceEmbeddings

from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


class DataAgentContext(TypedDict):
    llm: BaseChatModel                                # LLM（可注入 Fake 用于测试）
    embedding_client: HuggingFaceEmbeddings           # 向量化客户端
    column_qdrant_repository: ColumnQdrantRepository  # 字段向量库
    metric_qdrant_repository: MetricQdrantRepository  # 指标向量库
    value_es_repository: ValueEsRepository            # 字段值全文索引库
    meta_mysql_repository: MetaMysqlRepository        # 元数据库
    dw_mysql_repository: DWMysqlRepository            # 数据仓库（只读）
