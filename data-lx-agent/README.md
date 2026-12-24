# 数仓灵犀（data-lx-agent）

NL2SQL + RAG 智能数据问答系统 —— 用户用自然语言提问，系统检索数仓元数据，引导大模型生成 SQL，执行后流式返回结果。

## 项目概述

- **核心能力**：自然语言 → SQL（NL2SQL）+ 元数据检索（RAG）
- **技术栈**：FastAPI + SQLAlchemy + Qdrant + Elasticsearch + LangChain/LangGraph + LLM（OpenAI 兼容接口）
- **Embedding**：BAAI/bge-large-zh-v1.5（本地加载，维度 1024）

## 目录结构

```
data-lx-agent/
├── main.py              # FastAPI 入口
├── pyproject.toml       # uv 依赖声明
├── docker-compose.yml   # 基础服务编排（MySQL/Qdrant/ES/Kibana）
├── conf/
│   └── app_config.yaml  # 全局配置（logging/db_meta/db_dw/qdrant/embedding/es/llm）
├── prompts/             # 智能体提示词
├── logs/                # 日志目录
├── mysql/init/          # MySQL 初始化脚本（meta/dw/chat 三库）
├── app/
│   ├── conf/            # 配置结构定义（OmegaConf）
│   ├── core/            # 基础设施（config/log/context）
│   ├── clients/         # 客户端管理器（mysql/qdrant/es/embedding）
│   ├── models/          # 业务实体类
│   ├── repositories/    # 数据访问层
│   ├── services/        # 业务逻辑层
│   ├── scripts/         # 脚本入口
│   ├── agent/           # 智能体（LangGraph）
│   └── api/             # 接口层（FastAPI）
├── eval/                # 评测用例与结果（当前基线 cases_chain.yaml）
├── frontend/            # React + Echarts 前端
├── scripts/             # 校验与工具脚本（契约探针、manifest 校验、冒烟）
├── tests/               # 守卫单测（pytest）
└── data/                # 本地数据目录（不入库）
```

## 启动前准备

LLM 走 OpenAI 兼容接口，端点与模型名通过环境变量读取（不写入配置文件），任选一种方式设置：

```powershell
# 方式一：PowerShell 环境变量（当前会话生效）
$env:LLM_API_KEY="sk-..."
$env:LLM_BASE_URL="https://<兼容地址>/v1"   # 留空则走 langchain 推断
$env:LLM_MODEL="<模型名>"
```

```bash
# 方式二：.env 文件（复制 .env.example 为 .env 并填入真实值）
uv run --env-file .env python main.py
```

> 若 PowerShell 中文报错显示乱码，先执行 `chcp 65001`，或临时设置 `$env:PYTHONUTF8="1"`。
> 环境变量必须在启动进程前设置；进程内再改无效（配置在 import 时已解析）。
> .env 用记事本或 Set-Content -Encoding utf8 写；不要用 -Encoding ascii 写含中文的内容。

### 前端如何拿到 token

前端没有登录页，接口鉴权（M1b-3 起 `/api/query` 与三个会话接口都要求身份）
通过 `VITE_DEV_TOKEN` 获取 token。先签一个：

```bash
uv run python scripts/mint_token.py --persona hq_admin
```

把它写进 `data-lx-agent/frontend/.env.local`：

```bash
# data-lx-agent/frontend/.env.local
VITE_DEV_TOKEN=<用 mint_token 签的 token>
```

运行期也可在浏览器控制台临时换人（优先级低于 `VITE_DEV_TOKEN`）：
`localStorage.setItem('token', '<另一个 token>')`。
两者都没有时接口返回 401，控制台会打印 `[apiFetch] 401：token 缺失或失效`。

## 快速开始

```bash
# 1. 安装依赖（需 uv）
uv sync

# 2. 启动基础服务
docker compose up -d

# 3. 启动后端
uv run fastapi dev
```

## 开发规范

遵循 `openspec/project.md` 中的底层约束（SQL 只读、技术栈锁定、目录分层等）。
