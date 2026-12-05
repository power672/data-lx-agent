# Spec: T1 项目初始化

## 目标

创建 `data-lx-agent` Python 工程骨架，落地 uv 项目配置与目录结构，使项目具备可复现的依赖管理能力。

## 需求

### 1. uv 工程配置

- 项目使用 `uv` 管理依赖与虚拟环境（约束 B）。
- 根目录包含 `pyproject.toml`，声明项目名 `data-lx-agent`、Python 版本 `>=3.11`。
- 依赖声明与文档 3.2 节完全一致（版本锁定），并含 `dev` 依赖组（pytest）。
- 依赖清单以 `openspec/reference/pyproject.toml` 为准。

### 2. 目录骨架

按 `openspec/project.md` 第 3 节裁定的目录结构创建骨架（core + repositories 分层，clients 与 core 并存）：

```
data-lx-agent/
├── main.py
├── pyproject.toml
├── docker-compose.yml
├── conf/
│   ├── app_config.yaml
│   └── meta_config.yaml
├── prompts/
├── logs/
└── app/
    ├── conf/
    ├── core/
    ├── clients/
    ├── models/
    ├── repositories/
    ├── services/
    ├── scripts/
    ├── agent/
    └── api/
```

- 每个 Python 包目录需含 `__init__.py`（`app/` 及其子包；`conf/`、`prompts/`、`logs/` 除外）。
- `logs/` 目录需存在且加入 `.gitignore`。

### 3. 入口脚本

- `main.py` 为 FastAPI 入口占位（本任务仅占位，不实现接口逻辑，接口在后续任务交付）。

## 验收标准

**Given** 项目根目录为 `data-lx-agent`

**When** 执行 `uv sync` 或 `uv add` 安装依赖

**Then**
- [ ] `pyproject.toml` 存在，`name = "data-lx-agent"`，`requires-python >= 3.11`
- [ ] 依赖版本与 `openspec/reference/pyproject.toml` 完全一致（逐条比对通过）
- [ ] 目录骨架完整，所有声明的目录均存在
- [ ] `app/` 及所有 Python 子包（core/clients/models/repositories/services/scripts/agent/api）均含 `__init__.py`
- [ ] `logs/` 目录存在，`.gitignore` 包含 `logs/` 与 `.venv/`

**When** 执行 `python -c "import app"`（在虚拟环境激活后）

**Then**
- [ ] 无 ImportError，`app` 可正常导入

---

## 明确不在本任务范围

- 不实现任何业务逻辑、客户端、配置加载逻辑（由 T3–T6 交付）
- 不创建 `data-lx-agent-frontend` 前端目录
