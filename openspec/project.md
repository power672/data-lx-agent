# 数仓灵犀 · OpenSpec 探索结论文档

> 本文件是 OpenSpec **Explore（探索）阶段**的产物，用于锁定项目边界、技术选型约束与底层铁律。
> 后续所有 spec / proposal / tasks 均不得违反本文约束。

---

## 1. 项目边界（Scope）

**数仓灵犀** 是一个 NL2SQL + RAG 的智能数据问答系统：用户用自然语言提问，系统检索数仓元数据，引导大模型生成 SQL，执行后流式返回结果。

### 1.1 在范围内（In Scope）

| 能力 | 说明 |
| --- | --- |
| 自然语言 → SQL | 将中文问题转换为可执行的 SELECT 语句 |
| 元数据检索（RAG） | 三路召回：向量（Qdrant）+ 全文（ES）+ 元数据（MySQL） |
| SQL 校验与自纠正 | validate → 通过执行 / 失败纠正后重执行 |
| 结果流式返回 | 通过 SSE 推送执行进度（stage）、底层 SQL（sql）与最终结果（result） |
| 元数据知识库构建 | 同步脚本：元数据入库 + 向量索引 + 全文索引 |
| 多轮对话记忆 | 以 thread_id 区分会话，结合历史上下文理解指代与省略 |
| 结果可视化 | 前端以图表（Echarts）展示查询结果 |

### 1.2 不在范围内（Out of Scope）

- 数仓 ETL、数仓建模（`dw` 为本地模拟数仓，由 seed 脚本生成；运行时只读）
- 用户权限体系、登录鉴权
- 对数据仓库业务数据的任何写入

---

## 2. 底层约束（铁律，不可违反）

### 约束 A · 数据安全（最高优先级）

- **A1（显式固化）**：系统生成的 SQL **只允许 `SELECT`**。`validate_sql` 节点必须强制拦截一切 `INSERT / UPDATE / DELETE / DROP / TRUNCATE / ALTER / CREATE / GRANT / REPLACE` 等 DML/DDL 语句；命中即视为非法，进入 `correct_sql` 纠正或直接失败，**绝不允许执行**。
- **A2**：生成 SQL 必须经过 `validate_sql` 校验，通过后才进 `execute_sql`；不可跳过校验直接执行。
- **A3**：`dw` 库连接应使用**只读账号/只读会话**作为纵深防御（应用层白名单 + 数据库层只读权限双层保障）。

### 约束 B · 技术栈（不可替换）

| 组件 | 选型 | 用途 |
| --- | --- | --- |
| Web 框架 | FastAPI 0.128.0 | API 入口 |
| ORM | SQLAlchemy 2.0.46 | 数据库读写与事务 |
| MySQL 异步驱动 | asyncmy 0.2.11 | 全异步数据库访问 |
| 向量数据库 | Qdrant（qdrant-client 1.16.2） | 字段/指标向量存储与相似度检索 |
| 全文检索 | Elasticsearch 8.x（async 客户端） | 维度取值倒排索引 |
| Embedding 模型 | BAAI/bge-large-zh-v1.5（1024 维） | 中文语义向量 |
| Embedding 推理 | 本地加载（HuggingFaceEmbeddings） | 进程内推理，无独立服务 |
| LLM 编排 | LangChain 1.2.7 + LangGraph 1.0.7 | Agent 工作流 |
| LLM | langchain-deepseek 1.0.1 | 大模型 |
| 中文分词 | jieba 0.42.1 | 关键词提取 |
| 配置 | OmegaConf 2.3.0 + PyYAML 6.0.3 | 配置管理 |
| 日志 | Loguru 0.7.3 | 日志 |
| 依赖/环境 | uv + Docker Compose | 包管理 + 基础服务 |

### 约束 C · 数据架构

- **C1**：MySQL 三库分离 —— `meta`（元数据中心）+ `dw`（模拟数仓引擎，只读）+ `chat`（会话数据），不可混用；会话数据只能写入 `chat`。
- **C2**：元数据 4 张表固定 —— `table_info`、`column_info`、`metric_info`、`column_metric`。
- **C3**：字段语义角色必须支持 `primary_key` / `foreign_key` / `measure`（度量）/ `dimension`（维度），这是 NL2SQL 语义导航的核心。
- **C4**：三路召回缺一不可 —— Qdrant（字段 + 指标向量）、ES（维度取值全文）、MySQL（元数据持久化）。

### 约束 D · Agent 工作流（13 节点固定）

工作流顺序与分支逻辑固定，不可随意增删节点：

```
guard_intent（写意图门禁，命中即终止）
  → extract_keywords
  → recall_column / recall_metric / recall_value（三路并行召回）
  → merge_retrieved_info
  → filter_metric + filter_table
  → add_extra_context
  → generate_sql
  → validate_sql
      ├─ 通过 → execute_sql → END
      └─ 失败 → correct_sql → execute_sql → END
```

> 节点数以 app/agent/graph.py 的 add_node 为准（13 个）；validate_sql 失败走 correct_sql 回环。
> 其中 guard_intent 位于图入口，命中写意图（改/删/授权/DDL）直接 END，不进入召回与生成。

### 约束 E · 接口与交互

- **E1**：查询接口用 **SSE（Server-Sent Events）** 流式返回，实时推送执行阶段与结果。
- **E2**：响应字段名固定 —— 前端依赖 `data.stage`（阶段）、`data.sql`（底层 SQL）、`data.result`（结果数组）、`data.error`（错误）解析，后端不可更改字段名。详见 `openspec/specs/sse-protocol.md`。
- **E3**：接口框架为 FastAPI，使用其流式响应、中间件、生命周期事件、依赖注入能力。
- **E4**：多轮对话记忆 —— 以 `thread_id` 区分会话，`chat_history` 从 MySQL `chat` 库读取（最近 5 轮）；LangGraph MemorySaver 仅作运行时状态，不再作为历史来源。详见 `openspec/specs/query-api.md` 与 `openspec/specs/conversation-storage.md`。

---

## 3. 目录结构裁定

以文档第 5、6 章的 `core` + `repositories` 分层为准（已与团队确认）。

```
data-lx-agent/
├── main.py                          # FastAPI 入口
├── pyproject.toml                   # uv 依赖声明
├── docker-compose.yml               # 基础服务编排（参考 openspec/reference/）
├── conf/
│   ├── app_config.yaml              # 全局参数（logging/db_meta/db_dw/qdrant/embedding/es）
│   └── meta_config.yaml             # 知识库同步专用（表/指标定义）
├── prompts/                         # 智能体提示词（7 个 .prompt）
├── logs/                            # 日志目录
└── app/
    ├── conf/                        # 配置结构定义（OmegaConf）
    ├── core/                        # 基础设施（config/log/lifespan/context）
    ├── clients/                     # 客户端管理器（mysql/qdrant/es/embedding）
    ├── models/                      # 业务实体类（table_info/column_info/metric_info/column_metric/value_info）
    ├── repositories/                # Repo 层（mysql/meta、mysql/dw、qdrant、es）
    ├── services/                    # Service 层（meta_knowledge_service、query_service）
    ├── scripts/                     # 脚本入口（build_meta_knowledge.py）
    ├── agent/                       # 智能体（graph/state/context/llm/nodes）
    └── api/                         # 接口层（routers/schemas/dependencies）
```

> 说明：`app/clients/` 与 `app/core/` 并存 —— `clients/` 专放各外部服务的客户端管理器，`core/` 放横切基础设施（配置、日志、生命周期、上下文）。`repositories/` 依赖 `clients/` 与 `models/`。

---

## 4. 已确认的决策记录（Explore 阶段）

| # | 决策点 | 结论 |
| --- | --- | --- |
| 1 | SQL 只读 | 显式固化为硬约束（约束 A1），应用层白名单 + 数据库只读账号双层保障 |
| 2 | 目录结构 | 以第 5/6 章 `core` + `repositories` 分层为准 |
| 3 | 第一批任务范围 | 仅 Foundation 层（T1–T6），不做业务逻辑 |
| 4 | 环境 | 已就绪（Docker 服务已启动、uv/Python 已配置）；需产出 pyproject.toml 依赖声明 + docker-compose.yml 参考配置便于重置 |

---

## 5. 文档中已修正的笔误

| 位置 | 原文 | 修正 |
| --- | --- | --- |
| 5.2 章 ES 索引实体 | `value_qdrant_repository.py` | `value_es_repository.py` |
| 章节编号 | `4.1.2`、`5.1.3`、两个 `6.3` | 编号错乱，不影响目录结构 |

## 6. 环境说明

- 文档中的密码字面量仅用于本地环境；实际以 `.env` / 环境变量为准。
