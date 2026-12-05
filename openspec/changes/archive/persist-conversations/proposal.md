# Proposal: 会话持久化（persist-conversations）

## Why

多轮记忆机制本身已验证可用（同会话二次追问能继承上一轮口径），但**会话没有持久化**，导致四个高频缺陷：

| # | 现象 | 根因 |
|---|---|---|
| P1 | 刷新页面 → 会话丢失 | `thread_id` 存在 `useRef`，刷新即重生成 |
| P2 | 刷新页面 → 聊天记录丢失 | `messages` 只在前端内存 |
| P3 | 重启后端 → 历史全丢 | `MemorySaver` 是进程内存 |
| P4 | 清掉会话就再也找不回 | 无会话列表、无入口 |
| P5 | 侧边栏一片空白 | 只有「新建会话」按钮，无列表 |
| P6 | 会话 ID 藏在底部 12px 灰字 | `mt-auto` 推到底部 |
| P7 | 无法删除会话 | 无删除能力，MemorySaver 只增不减 |
| P8 | 日志无 thread_id | 中间件只生成 request_id |
| P9 | 历史结果无法重绘图表 | 只存 SQL，没存 result |

本变更让「会话」成为**一等持久化对象**：刷新不丢、重启不丢、可列表、可切换、可删除。

## What

| 编号 | 内容 | 交付物 |
|---|---|---|
| T1 | 会话存储层 | `chat` 库 + `conversation` / `chat_turn` 两表 + 客户端管理器 + repository |
| T2 | 服务层改造 | `chat_history` 改为从 MySQL 读；流结束后落库；`thread_id` 进日志 |
| T3 | 会话 API | `GET /api/conversations`、`GET /api/conversations/{id}`、`DELETE /api/conversations/{id}` |
| T4 | 前端会话管理 | `thread_id` 落 localStorage；侧边栏会话列表；切换/删除/恢复渲染 |
| T5 | 集成验证 | 刷新、重启、切换、多轮、删除、隔离 |
| T6 | 基线同步 | `project.md` 的 C1/E4 修订 + `config.yaml` 同步 + 归档 |

## 底层约束（本阶段铁律 S1–S5）

### S1 · 会话数据独立库

- 会话表必须位于独立的 `chat` 库，**不得**混入 `meta`（元数据中心）或 `dw`（数仓只读）
- 理由：`MetaKnowledgeService` 会对 meta 库执行 truncate_all，混用有误删会话的风险

### S2 · chat_history 唯一来源是 MySQL

- `QueryService` 拼装 `chat_history` 时必须从 `chat` 库读最近 5 轮
- `MemorySaver` 保留（LangGraph 运行时需要），但**不再作为历史来源**
- 理由：多 worker 部署时 MemorySaver 各进程独立，会直接错乱

### S3 · SSE 契约不变

- `stage` / `sql` / `result` / `error` 四字段的名称、语义、时机一律不变
- 本变更只新增 REST 端点，不改 `/api/query` 的请求体与响应流

### S4 · 写库失败不阻断响应

- 落库在流结束后执行；任何写库异常只记日志，不得向用户抛出
- 理由：用户已经拿到答案，不能因为存盘失败而报错

### S5 · thread_id 前端持久化

- 前端启动时从 `localStorage` 恢复 `thread_id`；新建会话时写回
- 刷新页面后 `thread_id` 必须不变

## 本次要改动的基线（重要）

本变更会修改 `openspec/project.md` 的两条铁律，必须在 T6 中显式落地：

| 铁律 | 现在 | 改为 |
|---|---|---|
| **C1** | MySQL 双库分离（meta + dw），不可混用 | MySQL 三库分离（meta / dw / chat），不可混用；会话数据只能放 chat |
| **E4** | 以 thread_id 区分会话，LangGraph MemorySaver 持久化，历史最多 5 轮 | 以 thread_id 区分会话，chat_history 从 MySQL 的 chat 库读取、最多 5 轮；MemorySaver 仅作运行时状态 |

> 基线不是不能改，是要**写明改了什么、为什么改**。

## 不在范围内（Out of Scope）

- 用户体系与鉴权（无多用户，thread_id 即会话身份）
- 会话搜索、重命名、导出
- 移除 MemorySaver（保留，只是不再当历史来源）
- 会话的自动过期/TTL 清理
- 评测集（`eval-baseline` 负责）

## 验收总纲

```text
1. 提问 → 刷新页面 → 消息与 thread_id 均保留
2. 重启后端 → 刷新 → 历史仍在
3. 侧边栏列出会话（标题 + 时间），点击可切换
4. 切换会话后追问「那华东呢」，能承接该会话的上一轮
5. 删除会话 → 列表消失，conversation 与 chat_turn 同步清除
6. 多轮区分性测试（订单量 → 那华东呢）在切换后仍成立
7. 知识库重建（truncate meta 4 表）不影响 chat 库
8. SSE 四字段契约不变，前端解析逻辑不改
```

## 风险与回滚

| 风险 | 应对 |
|---|---|
| 现有 MySQL 容器不执行新的 init 脚本 | T1 提供手动建库命令 |
| 历史从 DB 读导致首轮变慢 | 单表索引 + 只取 5 行，可忽略 |
| 写库异常影响 SSE | S4：catch 后仅记日志 |
| 前端切换会话时状态错乱 | 切换前先 abort 进行中的请求（T4 落实） |
| 基线改了但没同步到 config.yaml | T6 必须两处同时改，验收用扫描验证 |
| 密钥掩码导致 Agent 误读密码 | 禁止其修改 password 字段；密码类验收由人独立执行 |
