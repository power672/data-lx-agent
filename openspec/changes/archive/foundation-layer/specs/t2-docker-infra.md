# Spec: T2 基础设施（Docker 基础服务）

## 目标

落地基础服务编排配置，使开发环境可通过 Docker Compose 一键启动/重置，服务端口与配置与文档一致。

## 需求

### 1. docker-compose.yml

以 `openspec/reference/docker-compose.yml` 为准，编排以下 4 个服务：

| 服务 | 镜像 | 端口 | 说明 |
| --- | --- | --- | --- |
| mysql | mysql:8.0 | 3306 | 元数据中心 + 模拟数仓（meta/dw 双库） |
| qdrant | qdrant/qdrant:latest | 6333/6334 | 向量数据库（REST + gRPC） |
| elasticsearch | 8.19.0 | 9200/9300 | 全文检索 |
| kibana | 8.19.0 | 5601 | ES 可视化调试 |

### 2. 关键约束

- MySQL root 密码 `123456`（与 app_config.yaml 一致）。
- MySQL 挂载初始化脚本，首次启动自动创建 `meta` 与 `dw` 两个库（utf8mb4）。
- Qdrant 向量维度 `embedding_size: 1024`（对应 BGE large-zh-v1.5）。
- ES 关闭安全认证（`xpack.security.enabled=false`），单节点模式。
- **ES 内存强制约束**：必须设置 `ES_JAVA_OPTS=-Xms512m -Xmx512m`，限制 JVM 堆内存，防止本地 Docker 内存耗尽。
- 各服务数据使用命名卷持久化。

### 3. MySQL 初始化脚本

- 提供 `mysql/init/*.sql`，创建 `meta`、`dw` 两库，字符集 utf8mb4。
- 以 `openspec/reference/mysql-init.sql` 为准。

## 验收标准

**Given** Docker 环境已就绪，`docker-compose.yml` 位于项目根目录

**When** 执行 `docker compose up -d`

**Then**
- [ ] 4 个服务全部进入 running 状态（`docker compose ps` 确认）
- [ ] `meta`、`dw` 两库已自动创建（连接 MySQL 确认，utf8mb4）
- [ ] 端口占用与文档一致：3306 / 6333 / 9200 / 5601

**When** 检查 Qdrant 配置

**Then**
- [ ] Qdrant 集合维度为 1024（后续 T5/T6 验证）

**When** 检查 Elasticsearch 容器环境变量

**Then**
- [ ] `ES_JAVA_OPTS=-Xms512m -Xmx512m` 已生效（容器内 `echo $ES_JAVA_OPTS` 确认，JVM 堆上限 512m）

---

## 明确不在本任务范围

- 不编写 Docker 使用教程（配置即交付）
- 不实现应用代码连接这些服务（由 T5 客户端管理器交付）
