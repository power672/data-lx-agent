# Tasks: 数仓灵犀 Foundation 层

> 执行顺序按依赖关系排定。全部为 Infrastructure 任务，不含业务逻辑。

## 依赖关系

```
T1 项目初始化 ──┬──> T3 配置加载 ──┬──> T4 日志
                │                  ├──> T5 客户端管理器 ──> T6 元数据模型
T2 基础设施 ────┘                  └──（T2 为 T5/T6 提供运行环境）
```

## 任务清单

| ID | 任务 | spec 文件 | 依赖 | 验收要点 |
| --- | --- | --- | --- | --- |
| T1 | 项目初始化 | specs/t1-project-init.md | 无 | pyproject.toml 依赖一致 + 目录骨架 + __init__.py |
| T2 | 基础设施 | specs/t2-docker-infra.md | 无 | 5 服务 running + meta/dw 双库创建 |
| T3 | 配置加载 | specs/t3-config.md | T1 | OmegaConf 强类型 + app_config 全局单例 |
| T4 | 日志模块 | specs/t4-logging.md | T3 | Loguru 双输出 + ContextVar request_id 隔离 |
| T5 | 客户端管理器 | specs/t5-client-managers.md | T2, T3 | MySQL/Qdrant/ES/Embedding 四类客户端可用 |
| T6 | 元数据模型 | specs/t6-meta-models.md | T2, T5 | 4 表建表 + 实体/mapper 无损往返 |

## 建议执行批次

- **批次 1**：T1 + T2（并行，互不依赖）
- **批次 2**：T3 + T4（依赖 T1）
- **批次 3**：T5 + T6（依赖 T2/T3/T5）

## 完成定义（DoD）

每个任务满足其 spec.md 中全部验收标准（`[ ]` 全勾选），且未违反 `openspec/project.md` 任何约束。
