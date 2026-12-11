# 数仓灵犀（data-lx-agent）

NL2SQL + RAG 智能数据问答系统 —— 用户用自然语言提问，系统检索数仓元数据，引导大模型生成 SQL，执行后流式返回结果。

## 项目概述

- **核心能力**：自然语言 → SQL（NL2SQL）+ 元数据检索（RAG）
- **技术栈**：FastAPI + SQLAlchemy + Qdrant + Elasticsearch + LangChain/LangGraph + DeepSeek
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
├── mysql/init/          # MySQL 初始化脚本（meta/dw 双库）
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

DeepSeek API Key 通过环境变量读取（不写入配置文件），任选一种方式设置：

```powershell
# 方式一：PowerShell 环境变量（当前会话生效）
$env:DEEPSEEK_API_KEY="sk-..."
```

```bash
# 方式二：.env 文件（复制 .env.example 为 .env 并填入真实值）
uv run --env-file .env python main.py
```

> 若 PowerShell 中文报错显示乱码，先执行 `chcp 65001`，或临时设置 `$env:PYTHONUTF8="1"`。
> 环境变量必须在启动进程前设置；进程内再改无效（配置在 import 时已解析）。
> .env 用记事本或 Set-Content -Encoding utf8 写；不要用 -Encoding ascii 写含中文的内容。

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
