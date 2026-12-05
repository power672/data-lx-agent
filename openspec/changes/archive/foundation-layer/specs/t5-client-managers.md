# Spec: T5 客户端管理器

## 目标

封装四类外部服务的客户端管理器，提供统一的初始化、连接与关闭生命周期，供 repositories 层调用。

## 需求

### 1. MySQL 客户端（app/clients/mysql_client_manager.py）

- 使用 `asyncmy` 作为异步驱动 + SQLAlchemy 异步引擎。
- 管理 `meta` 库与 `dw` 库两个引擎（或一个管理器支持多库）。
- 提供异步会话工厂（自动管理会话创建与关闭），连接池心跳检测开启。
- **强制约束（异步安全）**：`async_sessionmaker` 必须显式配置 `autoflush=False` 与 `expire_on_commit=False`。异步环境下 ORM 对象过期后会触发不可等待（不可 await）的隐式 I/O，导致 `MissingGreenlet` 等报错；关闭这两项可规避该问题。
- **安全约束**：`dw` 库连接遵循只读原则（约束 A3），为后续只读账号预留。

### 2. Qdrant 客户端（app/clients/qdrant_client_manager.py）

- 使用 `qdrant-client`，管理向量集合的连接。
- 支持设置集合的向量维度（`embedding_size: 1024`）与距离度量。
- 提供集合的创建/存在性判断/删除等基础操作封装。

### 3. Elasticsearch 客户端（app/clients/es_client_manager.py）

- 使用 `elasticsearch[async]` 的 `AsyncElasticsearch`。
- 封装 `init`（创建连接）与 `close`（异步关闭）生命周期。
- 连接 URL 由配置 host/port 拼接（`http://{host}:{port}`）。

### 4. Embedding 客户端（app/clients/embedding_client_manager.py）

- 使用 `langchain_huggingface` 的 `HuggingFaceEmbeddings` 在代码中**直接加载本地模型**，不再依赖远程 embedding HTTP 服务。
- 模型本地路径：`E:\学习\智数\models\BAAI\bge-large-zh-v1___5`（模型名 `BAAI/bge-large-zh-v1.5`，维度 1024）。
- 支持将文本转换为向量，并提供批量文本向量化能力（`embed_documents`）。
- 模型实例应惰性加载（首次调用时初始化），避免启动时阻塞。

### 5. 统一约定

- 每个管理器暴露全局单例（如 `mysql_client_manager`、`qdrant_client_manager`、`es_client_manager`、`embedding_client_manager`）。
- 支持 `init()` / `close()` 生命周期方法，便于在 FastAPI 生命周期事件中调用。

## 验收标准

**Given** 基础服务已启动（T2），配置正确（T3）

**When** 调用 MySQL 管理器执行 `SELECT 1`

**Then**
- [ ] 连接成功，返回结果
- [ ] 可访问 `meta` 与 `dw` 两个库

**When** 检查 MySQL 会话工厂配置

**Then**
- [ ] `async_sessionmaker` 的 `autoflush == False` 且 `expire_on_commit == False`
- [ ] 异步会话中读取已提交对象的属性不触发 `MissingGreenlet` 异常

**When** 调用 Qdrant 管理器创建 1024 维集合并写入一条向量

**Then**
- [ ] 集合创建成功，向量可写入并检索

**When** 调用 ES 管理器建立连接并查询索引

**Then**
- [ ] 连接成功，可执行基础索引查询

**When** 调用 Embedding 管理器向量化一段中文文本

**Then**
- [ ] 返回维度为 1024 的向量
- [ ] 模型从本地路径加载，不依赖远程 embedding 服务（无网络请求）

**When** 调用任一管理器的 `close()`

**Then**
- [ ] 连接正常关闭，无资源泄漏异常

---

## 明确不在本任务范围

- 不实现具体业务数据读写（由 repositories 层交付）
- 不实现 ES 索引 mapping、知识库同步逻辑（业务层，后续任务交付）
