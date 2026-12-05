# 数仓灵犀 · NL2SQL + RAG 智能数据问答

用中文提问，系统自动检索数仓元数据、生成 SQL、执行并可视化结果。

## 业务场景

模拟一家**自营连锁超市**的区域经营分析：5 大区、16 家门店、30 个商品（生鲜/日化/零食/饮料）、
500 名会员、4 个销售渠道，2025 全年 5000 笔订单。
面向的典型问题：
- 华东区今年销售额多少？
- 哪个品类卖得最好？
- 钻石会员贡献了多少？
- 线上线下渠道的差异在哪？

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
  → 关键词抽取（jieba）
  → 三路并行召回：Qdrant 字段 / Qdrant 指标 / ES 维度取值
  → 融合去重 → 过滤表与指标 → 补充时间/数据库上下文
  → 生成 SQL → EXPLAIN 校验 ──失败──→ 纠正（≤3 次）
  → 白名单校验 → 只读账号执行
  → SSE 流式返回 → React + Echarts 渲染
```

## 技术栈

| 层 | 选型 |
|---|---|
| 接口 | FastAPI + SSE |
| 编排 | LangGraph（13 节点） |
| 模型 | DeepSeek（langchain-deepseek） |
| 向量 | Qdrant + BGE-large-zh（本地加载） |
| 全文 | Elasticsearch 8（analysis-ik） |
| 存储 | MySQL 8（meta / dw / chat 三库） |
| 前端 | React 19 + TypeScript + Tailwind 4 + Echarts |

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
uv run python -m app.scripts.init_dw_tables
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml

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
├── specs/              基线契约（SSE / 查询 API / SQL 安全 / 会话存储）
└── changes/archive/    10 个已完成变更（含验收结论）

data-lx-agent/
├── app/                agent / api / clients / core / models / repositories / services
├── conf/               app_config.yaml、meta_config.yaml
├── mysql/init/         建库与只读账号脚本
├── frontend/           React + Echarts
└── test_agent_e2e.py   真实环境端到端测试
```

## 文档入口

1. 先读 [`AGENTS.md`](AGENTS.md) —— 交接说明、5 条铁律、禁止清单
2. 再读 [`openspec/project.md`](openspec/project.md) —— 项目边界
3. 然后 [`openspec/specs/`](openspec/specs/) —— 基线契约
4. 想看某个功能为什么这么做：`openspec/changes/archive/` 里每个变更都有 `verification.md`

## 开发约定

本项目使用 **OpenSpec 规格驱动开发**：

```
propose（写变更）→ 人工 review → apply（实现 + 验收）→ verify → archive
```

五条不可违反的铁律：

1. **A1** 生成的 SQL 只允许 `SELECT`，DML/DDL 必须被拦截
2. **A3** dw 库用只读账号 + 应用层白名单，双层防御
3. **E2** SSE 四字段 `stage / sql / result / error` 不可改名
4. **E4** 多轮记忆以 `thread_id` 区分，历史最多 5 轮
5. **K1** 知识库构建幂等（清空重建，重复执行不产生重复数据）

## 评测

评测集分两层：

| 集合 | 条数 | 基线 | 用途 |
|---|---|---|---|
| v1 回归集 | 26 | 100% | 防止改动破坏既有能力 |
| v2 难例集 | 20 | **80.0%**（48/60，三次一致） | 暴露真实短板 |

```powershell
cd data-lx-agent
uv run --env-file .env python eval/run_eval.py               # 全量
uv run --env-file .env python eval/run_eval.py --limit 5     # 只跑前 5 条
uv run --env-file .env python eval/run_eval.py --only F1,G1  # 只跑指定用例
uv run --env-file .env python eval/run_eval.py --file eval/cases-hard.yaml   # v2 难例集
```

结果输出到 `eval/results/<时间戳>.json`，含总准确率、分类准确率、失败明细与耗时。

> 100% 是**回归基线**，不代表能力上限——v1 的用词与元数据高度对齐。
> 真实难度由 v2 难例集度量；两套数字应同时报告。

> v2 单次结果存在 ±10pp 采样波动（temperature=0 也不保证逐字确定），故以三次均值作为基线。
> 稳定失败 4 条：H9 口语意图、H10 多指标选错、H11/H13 相对时间锚点。
> 经 intent-guard 改造后，refuse 类从 2/5 提升至 5/5；同一轮评测中采样方差由 ±15pp 收敛为 0。
> 注意：本轮同时修改了 generate_sql 的 prompt，方差收敛的**归因**需由 eval-stability 单独验证
> （H10/H13 从未被门禁拦截，却由抖动变为稳定失败，说明存在其他变量）。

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
