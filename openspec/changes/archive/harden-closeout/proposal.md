# Proposal: 收口加固（安全 · 基线 · 交接）

## Why

升级三（React + Echarts）已归档，产品闭环打通。但项目目前处于「能演示、不敢交付」状态，四个问题不会让 demo 失败，却会在下一次改动、换人接手、或日后上线时出事故：

| # | 现状 | 事故形态 |
|---|---|---|
| 1 | `conf/app_config.yaml` 明文存放 DeepSeek API Key | 截图、录屏、日后 push 都会泄露，key 可被盗刷 |
| 2 | 约束 A3 要求的「数据库只读账号」从未落地，`db_dw` 用 root | 只有应用层正则一道防线，最高优先级铁律处于违规状态 |
| 3 | `project.md` / `config.yaml` 仍写 TEI + 13 节点，与实现（本地模型 + 12 节点）冲突 | 任何 AI 读基线都会按错误约束设计，重犯已踩过的坑 |
| 4 | 四个已完成变更仍躺在 `changes/`，且没有 `AGENTS.md` | 新人/AI 分不清「在做 / 已做完」，读不到「先读什么、禁止什么」 |

> 版本控制（git init / push）经决定**暂缓**，不在本变更内，留待后续单独变更。

本变更不新增任何业务能力，只把项目从「能跑」抬到「可交付」。

## What

| 编号 | 动作 | 主要产物 |
|---|---|---|
| T1 | 密钥外置 | `${oc.env}` 读取 + `.env.example` + 启动校验 + 吊销旧 key |
| T2 | dw 只读账号 | `dw_reader`（仅 SELECT）+ `app_config` 切换 + 越权验证 |
| T3 | 基线纠偏 | `project.md` / `config.yaml` / `t2` / `t3` 去掉 TEI 与「13 节点」 |
| T4 | 交接与归档 | 根 `AGENTS.md` + 四个已完成变更归档 + `verification.md` |

## 底层约束（本阶段铁律 H1–H5）

### H1 · 密钥零明文

- 项目目录内（除 `.env`）不得出现任何 `sk-` 开头的真实 key
- 配置只允许 `${oc.env:DEEPSEEK_API_KEY,""}` 形式引用
- `.env` 不入库（`.gitignore` 已忽略）；只保留 `.env.example` 占位符
- 旧 key 必须在 DeepSeek 控制台吊销，删除本地文件不算完

### H2 · 数据库层只读（落实约束 A3）

- `db_dw` 必须使用只读账号 `dw_reader`，仅授予 `dw.*` 的 `SELECT`
- 应用层白名单（`sql_utils.is_readonly_sql`）保留，形成双层防御
- 验收以「用该账号执行 `INSERT` 被数据库拒绝」为证，不能只看配置

### H3 · 基线与实现一致

- `project.md` / `config.yaml` 的技术栈、节点数、端口必须与代码事实一致
- TEI / 8081 不得在活动文档中残留，仅 `archive/` 允许作为历史存在
- 节点数以 `app/agent/graph.py` 的 `add_node` 调用为准（12 个）

### H4 · 交接可执行

- `AGENTS.md` 必须让一个没读过本项目历史的 AI，5 分钟内知道：先读什么、禁止做什么、改完怎么验
- 禁止事项至少覆盖：改 SSE 字段名、跳过 `validate_sql`、明文密钥、绕过 `filter_table`

### H5 · 执行留痕（无 git 阶段的替代）

- 每个任务完成后，在 `harden-closeout/progress.md` 追加一条：日期 / 任务 / 改动文件 / 验证命令 / 输出摘要
- `tasks.md` 的勾选必须有对应 progress 记录，不允许只打勾不留证
- 任务开始前先记录「将改哪些文件」，便于人工还原

## 不在范围内（Out of Scope）

- 不改业务代码、不改 SSE 契约、不动前端组件
- 不做版本控制（`git init` / push）——延后至 `init-version-control` 变更
- 不做会话持久化——下一个变更 `persist-conversations`
- 不做评测集与准确率回归——再下一个变更 `eval-baseline`
- 不做部署 / 反向代理 / 鉴权

## 验收总纲（全部满足才算完成）

```text
1. 项目目录内扫描 "sk-"（排除 .venv / node_modules）无命中
2. 未设置 DEEPSEEK_API_KEY 时 get_llm() 抛中文 RuntimeError
3. dw_reader 执行 INSERT 返回 1142（command denied），SELECT 正常，E2E 6 问题全绿
4. openspec/ 内扫描 TEI / 8081 / 13 节点，仅 archive/ 命中
5. 根目录 AGENTS.md 存在，能回答「先读什么 / 禁止什么 / 怎么验」
6. openspec/changes/ 下除本变更外无其他未完成变更（四个已完成变更已归档）
```

## 风险与回滚

| 风险 | 应对 |
|---|---|
| 切只读账号后知识库构建失败 | 构建脚本只读 dw，只读足够；先 `SELECT 1` 排除授权问题 |
| MySQL init 脚本只在空数据目录执行 | 现有容器手动执行一次，命令写入 T2 |
| `oc.env` 缺省空串导致静默失败 | 在 `get_llm()` 显式校验，抛中文错误 |
| 无 git，改坏无法一键回滚 | 每个任务前在 progress.md 记录「改了哪些文件 / 改前值」，必要时手工还原 |
| 归档后工具找不到变更 | 回滚 = 目录移回 `changes/` |

## 交付顺序

`T1 → T2 → T3 → T4`（T1 可先行；T3/T4 纯文档，可并行）
允许分批 apply：先 T1，验收通过再 T2，以此类推。

## 后续路线（SDD 迭代）

1. `harden-closeout`（本变更）→ 2. `persist-conversations` → 3. `eval-baseline` → 4. `init-version-control`
