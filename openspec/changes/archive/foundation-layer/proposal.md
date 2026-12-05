# Proposal: 数仓灵犀 Foundation 层

## Why

数仓灵犀是一个从 0 到 1 的 NL2SQL + RAG 智能数据问答系统。在开发任何业务逻辑（知识库构建、智能体、接口）之前，必须先搭建稳固的基础设施底座：项目工程骨架、基础服务、配置管理、日志、各类客户端与数据模型。地基不稳，上层所有功能都无从谈起。

## What Changes

本次变更只交付 **Foundation 层**（T1–T6），不涉及任何业务逻辑：

- T1 项目初始化：uv 工程 + 目录骨架 + pyproject.toml 落地
- T2 基础设施：docker-compose.yml + MySQL 初始化脚本落地
- T3 配置加载：OmegaConf 配置系统 + app_config.yaml 结构定义
- T4 日志模块：Loguru + ContextVar(request_id)
- T5 客户端管理器：MySQL / Qdrant / Elasticsearch / Embedding
- T6 元数据模型：4 张表的业务实体 + ORM 实体 + mapper

## 范围边界

- **在范围内**：上述 T1–T6 全部基础设施能力
- **不在范围内**：知识库构建脚本、智能体工作流、API 接口、前端

## 约束

遵守 `openspec/project.md` 中的全部底层约束（技术栈锁定、目录结构以 core+repositories 为准、SQL 只读、中文 artifacts 等）。

## 验收总纲

各任务 spec 见 `specs/` 目录，每份 spec 均含明确的 Given/When/Then 验收标准。
