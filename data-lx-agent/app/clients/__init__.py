"""客户端管理器全局单例

统一实例化各客户端管理器，供 repositories 层调用。
"""

from app.conf.app_config import app_config
from app.clients.es_client_manager import ESClientManager
from app.clients.embedding_client_manager import EmbeddedClientManager
from app.clients.mysql_client_manager import MysqlClientManager
from app.clients.qdrant_client_manager import QdrantClientManager

# MySQL：元数据中心 + 模拟数仓（只读）
meta_mysql_client_manager = MysqlClientManager(app_config.db_meta)
dw_mysql_client_manager = MysqlClientManager(app_config.db_dw)

# MySQL：会话库（chat）
chat_mysql_client_manager = MysqlClientManager(app_config.db_chat)

# Qdrant 向量数据库
qdrant_client_manager = QdrantClientManager(app_config.qdrant)

# Elasticsearch 全文检索
es_client_manager = ESClientManager(app_config.es)

# Embedding（本地模型加载）
embedding_client_manager = EmbeddedClientManager(app_config.embedding)
