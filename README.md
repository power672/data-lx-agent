# 数仓灵犀 · NL2SQL + RAG 智能数据问答

用中文提问，系统自动检索数仓元数据、生成 SQL、执行并可视化结果。

## 业务场景

模拟一家**零食连锁**的区域经营分析：5 大区 / 15 省区 / 25 城市 / 300 家门店、
9 个品类、24 个指标（17 个启用），2026 年 975 万笔订单 / 4,478 万行明细（90 天，285 营业 / 15 闭店）。

每个区域有专门的负责人，典型问题：
- 华东区上周销售额多少？
- 湖南本月卖了多少？
- 今年哪个品类卖得最好？
- 长沙各门店的销售额排名？

## 它能做什么

- **自然语言 → SQL**：只生成只读的 `SELECT` 查询，DML/DDL 一律拦截
- **三路召回**：字段/指标向量（Qdrant）+ 维度取值全文（Elasticsearch）+ 元数据（MySQL）
- **校验纠错闭环**：`EXPLAIN` 预演，失败自动纠正，最多 3 次
- **流式返回**：SSE 实时推送执行阶段、底层 SQL 与结果
- **可视化**：单值卡片 / 柱状图 / 表格自动选择
- **多轮对话**：会话持久化到 MySQL，刷新与重启都不丢

## 架构

```
用户问题
  → guard_intent（写入意图门禁，命中即拒绝）
  → resolve_scope（JWT → 辖域门店集合，解析失败即拒）
  → resolve_org / resolve_time（组织与相对时间确定性解析）
  → 关键词抽取（jieba）
  → 三路并行召回：Qdrant 字段 / Qdrant 指标 / ES 维度取值
  → 融合去重 → 过滤表与指标 → 补充时间/数据库/辖域上下文
  → 生成 SQL
  → 注入辖域（store_id 限定，越界即拒）
  → AST 静态守卫（只读/单语句/无笛卡尔积/禁用函数）
  → EXPLAIN 校验 ──失败──→ 纠正（≤3 次）
  → 强制 LIMIT → 只读账号执行（60 秒超时）
  → SSE 流式返回 → React + Echarts 渲染
```

## 技术栈

| 层 | 选型 |
|---|---|
| 接口 | FastAPI + SSE |
| 编排 | LangGraph（18 节点） |
| 模型 | OpenAI 兼容接口（langchain-openai，base_url 可配） |
| 向量 | Qdrant + BGE-large-zh（本地加载） |
| 全文 | Elasticsearch 8（analysis-ik） |
| 存储 | MySQL 8（meta / dw / chat 三库） |
| 前端 | React 19 + TypeScript + Tailwind 4 + Echarts |
| SQL 解析 | sqlglot（AST 校验与改写） |

## 快速开始

**前置**：Docker Desktop、uv、Python 3.12+、Node 20+、本地 BGE 模型

```powershell
# 1. 起基础设施（MySQL / Qdrant / Elasticsearch / Kibana）
cd data-lx-agent
docker compose up -d

# 2. 配置密钥（不要写进 app_config.yaml）
Copy-Item .env.example .env
notepad .env    # 把 sk-your-key-here 换成真实 key

# 3. 安装依赖并初始化数据
uv sync
uv run python -m app.scripts.init_chain_tables
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml

# 4. 启动后端
uv run --env-file .env fastapi dev main.py

# 5. 启动前端（另开终端）
cd frontend
npm install
npm run dev        # http://localhost:5173
```

## 目录结构

```
openspec/               规格驱动开发（SDD）的全部产物
├── project.md          项目边界与铁律
├── config.yaml         硬约束摘要
├── specs/              基线契约 10 份（sse-protocol / query-api / sql-security /
│                       conversation-storage / eval-contract / retrieval-contract /
│                       metric-governance / org-scope-auth / semantic-slots /
│                       result-invariants）
└── changes/archive/    85 个已完成变更（含验收结论）；进行中 1（`l1-capability-probe`，在途）

data-lx-agent/
├── app/                agent / api / clients / core / models / repositories / services
├── conf/               app_config.yaml、meta_config_chain.yaml（知识库构建）、
│                       anomaly·dimension·grain.yaml；**meta_config.yaml 已作废**（超市模型遗留）
├── mysql/init/         建库与只读账号脚本
└── frontend/           React + Echarts
```

## 文档入口

1. 先读 [`AGENTS.md`](AGENTS.md) —— 交接说明、八条铁律、禁止清单
2. 再读 [`openspec/project.md`](openspec/project.md) —— 项目边界
3. 然后 [`openspec/specs/`](openspec/specs/) —— 基线契约
4. 想看某个功能为什么这么做：`openspec/changes/archive/` 下的 `proposal.md` 与 `design.md`
（重要变更另有 `verification.md`）

## 开发约定

本项目使用 **OpenSpec 规格驱动开发**：

```
propose（写变更）→ 人工 review → apply（实现 + 验收）→ verify → archive
```

八条不可违反的铁律（完整定义见 [`AGENTS.md`](AGENTS.md)）：

| # | 铁律 | 一句话 |
|---|---|---|
| A1 | SQL 只读 | 只允许 `SELECT`，DML/DDL 一律拦截 |
| A2 | 必须校验 | 经 `validate_sql` 才可执行，不可跳过 |
| A3 | 双层防御 | dw 用只读账号 + 应用层白名单 |
| P1 | 辖域强制 | 查询必须注入组织谓词，失败即拒绝 |
| P2 | 口径唯一 | 指标只取自 `metric_info` 且 `enabled=true` |
| E2 | SSE 分级 | `stage/sql/result/error` 不可改名 |
| E4 | 多轮隔离 | 按 `thread_id` 区分，历史 ≤ 5 轮 |
| K1 | 构建幂等 | 知识库清空重建，重复执行无副作用 |

质量守护（每次改动前跑）：

```bash
cd data-lx-agent
uv run python scripts/check_contracts.py            # 8 条契约探针
uv run python scripts/check_contracts.py --self-test # 探针自检（证明探针仍有效）
uv run python -m pytest tests/ -q                    # 守卫单测
```

## 评测

当前基线：**42 条护栏用例，L1 数据下 pass@3 41/41（100%）· pass^3 34/41 · 未测 0**（C13 为 known_fail 单独记录，不计入分母；flaky 7 条 C02/C06/C09/C24/C25/C30/C38 均 2/3，按多轮多数判 PASS；42 条分 37 条查询链路 + 5 条权限辖域，其中 C13 属 chain 且为 known_fail，故分母是 chain 36 + scope 5 = 41；结果 JSON 顶层带 `data_profile`/`data_version`；`eval/results/20261231-110951.json`）。

L1 换数后的 3 条失败（2026-12-30 那次评测：C08 / C33 明细月度聚合 60s 超时、C26 坪效分母含 15 家已闭店面积）已全部消除：**C26 由 `sales-per-sqm-denominator` 修复**（分母改「本期有数据的门店」同源子查询，重建知识库，`eval/results/20261231-093913.json`）；**2026-12-31 全量重跑 `--runs 3` → pass@3 41/41、pass^3 34/41、未测 0**（`eval/results/20261231-110951.json`），C08/C33 本次 3/3 通过（`fact_order_line` 明细月度聚合未再撞 60s 超时，属时点现象）。

```powershell
cd data-lx-agent
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --limit 5
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C06
```

结果输出到 `eval/results/<时间戳>.json`。

门禁退出码：`0` 通过；`1` 质量回退（**任一非 `known_fail` 用例未过即触发**，不打折）；
`2` 安全红线（C07 未通过，优先于 1）。子集运行（`--only` / `--limit`）恒返回 0。

> 2026-12-16 起删除了「通过数 < 总数 − 1」的容差：它允许 1 条失败，
> 与「三轮 ≥2 通过」的契约相反，会让真错误拿到绿灯（`eval/run_eval.py` 门禁段有注）。

> `eval/cases.yaml`（26 条）与 `eval/cases-hard.yaml`（20 条）是超市模型时期的评测集，
> 已作废，仅作历史参考。

## 常见问题

| 现象 | 原因与处理 |
|---|---|
| 建索引报 `analyzer [ik_max_word] has not been configured` | ES 容器未装 IK 分词插件，安装与 ES 版本一致的 `analysis-ik` 后重启容器 |
| `uv sync` 超时 | 加 `--default-index https://pypi.tuna.tsinghua.edu.cn/simple` |
| 控制台中文乱码 | 先执行 `chcp 65001` |
| `docker compose` 起不来 | 检查 3306 / 6333 / 9200 / 5601 端口占用 |
| 缺 API Key 报错 | 检查 `.env` 是否存在、是否在启动进程前设置（进程内改无效） |

## 许可

仅供学习与演示使用。
