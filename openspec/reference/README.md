# reference 目录

本目录有两类内容，用途不同。

## templates/ —— 官方模板（现行）

从 OpenSpec v2.2.0 的 `schemas/spec-driven/templates/` 抄录，写变更时对照使用。

## 根目录三个文件 —— 早期历史基线（已过时）

| 文件 | 来历 | 当前应以何为准 |
|---|---|---|
| `docker-compose.yml` | foundation-layer 变更把「以此为准」写进任务 | 仓库根 `docker-compose.yml` |
| `pyproject.toml` | 同上 | `data-lx-agent/pyproject.toml` |
| `mysql-init.sql` | 同上 | 容器实际挂载的初始化脚本 |

保留原因：早期归档变更的 specs 里写着「以 `openspec/reference/xxx` 为准」，
删掉会让历史记录悬空。**但不要拿它们当当前配置读。**