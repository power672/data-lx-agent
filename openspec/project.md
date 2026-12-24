# 数仓灵犀 · OpenSpec 探索结论文档

> 本文件是 OpenSpec **Explore（探索）阶段**的产物，用于锁定项目边界、技术选型约束与底层铁律。
> 后续所有 spec / proposal / tasks 均不得违反本文约束。

> **版本：v2（2026-12）** 适用"万店连锁多角色问数"迭代。v1 条款对历史 change 仍有效，
> 冲突时以本版为准。变更依据：`openspec/changes/baseline-v2/`。

---

## 1. 项目边界（Scope）

**数仓灵犀** 是一个 NL2SQL + RAG 的智能数据问答系统：用户用自然语言提问，系统检索数仓元数据，引导大模型生成 SQL，执行后流式返回结果。

### 1.0 业务规模（v2）

自营 + 加盟混合的休闲零食连锁：总部—大区—省区—城市—门店五层组织，
门店规模按 `--stores` 参数化（演示档 100~2,000 家，生产参照 2.2 万家）。
数据为按公开经营口径校准的**缩比模拟数据**，不代表任何企业内部真实数据。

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
- 完整的账号体系（注册 / 登录页 / 权限管理后台）
- 组织间多租户隔离（本项目是单组织内多角色，非 SaaS）
- 对数据仓库业务数据的任何写入

> 注：**鉴权与辖域强制不在排除之列** —— 铁律 P1 要求查询必须注入组织谓词，
> 因此服务端需解析身份（`Authorization`）并做行级/列级/指标级过滤；
> 排除的是「账号体系」与「多租户」，不是「校验与限域」。
> 对应变更：M1b（鉴权 + 行级辖域注入 + 会话归属）。

---

## 2. 底层约束（八条铁律，不可违反）

| # | 编号 | 铁律 | 出处 |
|---|---|---|---|
| 1 | **A1** | 生成的 SQL 只允许 SELECT，DML/DDL 一律拦截 | §2.1 |
| 2 | **A2** | 必须经 `validate_sql` 校验后才可执行 | §2.1 |
| 3 | **A3** | `dw` 用只读账号/只读会话（离线造数例外） | §2.1 |
| 4 | **P1** | 查询必须注入组织辖域，注入失败即拒绝 | §2.2 |
| 5 | **P2** | 指标只能取自 `metric_info` 且 `enabled = true` | §2.2 |
| 6 | **E2** | SSE 字段分级：L0 不可删改，L1 需登记 | §2.6 |
| 7 | **E4** | 多轮记忆以 `thread_id` 区分，历史 ≤ 5 轮 | §2.6 |
| 8 | **K1** | 知识库构建幂等（清空重建） | §2.2 |

> 约束 D（工作流可预测）与 E1/E3（接口框架）属工程约束，单列于 §2.5、§2.6，不重复计入上表。
> 编号沿用 v1 的 A/E/K 体系并新增 P 段（P1/P2），未做重编号，以便历史 change 可追溯。

### 约束 A · 数据安全（最高优先级）

- **A1（显式固化）**：系统生成的 SQL **只允许 `SELECT`**。`validate_sql` 节点必须强制拦截一切 `INSERT / UPDATE / DELETE / DROP / TRUNCATE / ALTER / CREATE / GRANT / REPLACE` 等 DML/DDL 语句；命中即视为非法，进入 `correct_sql` 纠正或直接失败，**绝不允许执行**。
- **A2**：生成 SQL 必须经过 `validate_sql` 校验，通过后才进 `execute_sql`；不可跳过校验直接执行。
- **A3**：`dw` 库连接应使用**只读账号/只读会话**作为纵深防御（应用层白名单 + 数据库层只读权限双层保障）。
  > 例外：**离线建表与造数**脚本可使用 `db_dw_admin`（root），该账号不得出现在服务运行路径中。

### 约束 P · 辖域、口径与幂等（v2 新增）

- **P1（辖域强制）**：任何数据查询必须注入组织辖域谓词（`org_path` 前缀）；
  注入失败或解析不出表/字段时**拒绝执行**，不得降级放行。
- **P2（口径唯一）**：指标只能取自 `meta.metric_info` 且 `enabled = true`；
  口径变更必须走 OpenSpec 变更，禁止在提示词或代码中硬编码口径。
- **K1（知识库幂等）**：知识库构建为清空重建，重复执行不产生重复数据。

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
| LLM | OpenAI 兼容接口（langchain-openai），base_url 可配 | 大模型 |
| 中文分词 | jieba 0.42.1 | 关键词提取 |
| 配置 | OmegaConf 2.3.0 + PyYAML 6.0.3 | 配置管理 |
| 日志 | Loguru 0.7.3 | 日志 |
| SQL 解析 | sqlglot | AST 校验与谓词注入 |
| JWT 校验 | PyJWT | 解析 Authorization，解出身份 |
| 依赖/环境 | uv + Docker Compose | 包管理 + 基础服务 |

### 约束 C · 数据架构

- **C1**：MySQL 三库分离 —— `meta`（元数据中心）+ `dw`（模拟数仓引擎，只读）+ `chat`（会话数据），不可混用；会话数据只能写入 `chat`。
- **C2**：元数据 4 张表固定 —— `table_info`、`column_info`、`metric_info`、`column_metric`。表名与表数不变；**允许加列**，加列须走变更。当前 `metric_info` 含 7 个扩展列（B3）。
- **C3**：字段语义角色必须支持 `primary_key` / `foreign_key` / `measure`（度量）/ `dimension`（维度），这是 NL2SQL 语义导航的核心。
- **C4**：三路召回缺一不可 —— Qdrant（字段 + 指标向量）、ES（维度取值全文）、MySQL（元数据持久化）。
- **C5（数仓模型固定）**：模拟数仓 `dw` 固定为 14 张表 ——
  `dim_org` / `dim_store` / `dim_product` / `dim_member` / `dim_date` / `dim_channel`、
  `fact_order` / `fact_order_line`、`dws_store_day` / `dws_store_cate_day`、
  `ads_store_week` / `ads_store_month`、`fact_target` / `snapshot_inventory`。
  金额列一律 `DECIMAL(18,2)`；日期一律经 `dim_date` 关联，不得对日期做字符串运算。
  组织树固定 4 层（总部 / 大区 / 省区 / 城市），门店只挂城市层；
  取某节点下的全部门店，一律用 `dim_org.path` 前缀匹配（如 `o.path LIKE '/HQ/R01/%'`），
  **不得用 `parent_id` 过滤门店**（parent_id 只表达树结构，其子节点是大区/省区，不是门店）。
- **C6（时间口径）**：周为 ISO 自然周（周一至周日，跨年按 ISO 8601），月/年为自然月/自然年。
  周/月/年统计必须使用 `dim_date.week_key` / `month_key` / `year_key`，
  不得用 `date_id` 区间近似。同比用「可比日」（本月 1 日至今 vs 去年同月 1 日至同日）；
  YTD 为年初至今。相对时间（上周/本月/今年）由服务端解析，不依赖模型推算
  （已由 semantic-slots 变更落地，2026-12-10 归档）。

### 约束 D · 工作流可预测

> 工作流由 `graph-manifest.yaml` 声明；`graph.py` 的 `add_node` 集合必须与 manifest 的 `nodes` **完全一致**（数量与名称）。
> 节点可增删，但增删必须走变更并同步 manifest。
> 该过渡期已结束。`graph-manifest.yaml` 已于 2026-12 建立，
> 以 manifest 为唯一权威，`add_node` 与 manifest 必须一致（`check_graph_manifest` 校验）。

> 当前：`add_node` 共 18 个（`check_graph_manifest` 每次校验 18/18），
> 入口为 `guard_intent`（写意图门禁，命中即终止，不进入召回与生成）。
> `validate_sql` 失败走 `correct_sql` 回环，重试上限 3 次。

### 约束 E · 接口与交互

**E1**：查询接口用 **SSE（Server-Sent Events）** 流式返回，实时推送执行阶段与结果。
- **E2**：响应字段分两级。`[L0]` `stage` / `sql` / `result` / `error` 四字段**不可删、不可改名、类型不可变**；
  `[L1]` 扩展字段必须先在 `openspec/specs/sse-protocol/spec.md` 的登记表写入后方可推送。
  前端**必须忽略未知字段**。
**E3**：接口框架为 FastAPI，使用其流式响应、中间件、生命周期事件、依赖注入能力。
- **E4**：多轮对话记忆 —— 以 `thread_id` 区分会话，`chat_history` 从 MySQL `chat` 库读取（最近 5 轮）；LangGraph MemorySaver 仅作运行时状态，不再作为历史来源。详见 `openspec/specs/query-api/spec.md` 与 `openspec/specs/conversation-storage/spec.md`。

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
│   ├── meta_config_chain.yaml       # 知识库同步专用（当前：10 表 / 24 指标；dw 14 张链式表中的 10 张入元数据）
│   └── meta_config.yaml             # 已作废（超市模型遗留，勿用于构建）
├── prompts/                         # 智能体提示词（7 个 .prompt）
├── eval/                            # 评测用例与结果（基线 cases_chain.yaml）
├── tests/                           # 守卫单测（pytest）
├── frontend/                        # React + Echarts 前端
├── scripts/                         # 顶层工具脚本（契约探针 / 元数据校验 / 冒烟）
├── data/                            # 本地数据目录（不入库）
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
    ├── prompt/                      # 提示词加载器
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
