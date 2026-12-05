# Tasks: 会话持久化（T1–T6）

> 状态标记：[x] 已完成 · [ ] 待办
> 执行纪律：每个任务独立完成 + 独立验收；允许分批 apply。
> 本变更会修改 project.md 的 C1/E4，属于**基线变更**，必须走 T6。

## 依赖关系

```
T1（存储层）
  ↓
T2（服务层）──→ T3（API）
  ↓                ↓
T5（集成验证）←── T4（前端）
  ↓
T6（基线同步 + 归档）
```

---

## T1 · 会话存储层

**改动**
1. 新增 `data-lx-agent/mysql/init/03-chat-db.sql`：
```sql
CREATE DATABASE IF NOT EXISTS chat CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
2. 现有容器手动执行一次：
```powershell
Get-Content .\mysql\init\03-chat-db.sql -Raw | docker exec -i data-lx-mysql mysql -uroot -p123456
```
3. `conf/app_config.yaml` 增加 `db_chat` 段（与 db_meta 同结构，database: chat）
4. `app/conf/app_config.py`：`AppConfig` 增加 `db_chat: DBConfig`
5. 新增 `app/clients` 中的 `chat_mysql_client_manager` 并加入 `app/clients/__init__.py` 全局单例
6. 新增 `app/repositories/mysql/chat/models/base.py`（独立 `ChatBase`）与 `conversation.py` / `chat_turn.py` ORM 实体
7. 新增 `app/repositories/mysql/chat/chat_repository.py`，方法见 specs/s1
8. lifespan 启动时 init chat 客户端并 `ensure_tables()`，关闭时 close

**验收**
- [x] `chat` 库存在，两张表结构与 design.md 一致（`SHOW CREATE TABLE` 贴回）
- [x] `list_conversations()` 空表返回 `[]`
- [x] `add_turn` 两次后 turn_no 为 1、2，重复写触发唯一约束
- [x] `delete_conversation` 后两表均无记录

---

## T2 · 服务层改造

**改动**
1. `app/core/context.py` 增加 `thread_id_ctx_var`（默认 `-`）；`app/core/log.py` 的日志格式与 patcher 增加 thread 字段
2. `app/services/query_service.py`：
   - `_load_chat_history` 改为读 `chat_repository.get_recent_turns(thread_id, 5)`
   - 不再调用 `graph.aget_state`
   - 流式过程中记录 `sql_text` / `result_rows` / `error_text`
   - 流结束后调用 `add_turn`（含首轮建会话、失败落库、空轮次跳过、异常只记日志）
   - 入口设置 `thread_id_ctx_var`
3. 依赖注入链补 `chat_repository`（`app/api/dependencies.py`）

**验收**
- [x] 同一 thread 第二轮请求的 `chat_history` 含第一轮（日志可证）
- [x] 成功轮次落库，`json.loads(result_json)` 可还原数组
- [x] 失败轮次落库且 `error_text` 非空
- [x] 日志行含 thread_id，同会话两请求一致
- [x] 原有 E2E 6 题仍全绿

---

## T3 · 会话 API

**改动**
1. 新增 `app/api/schemas/conversation_schema.py`（列表项 / 详情 / 删除响应）
2. 新增 `app/api/routers/conversation_router.py`，实现三个端点
3. `main.py` 注册路由

**验收**
- [x] 三个端点返回 specs/s3 的结构
- [x] 不存在 thread_id → 404
- [x] 列表按 updated_at 倒序；turns 按 turn_no 升序
- [x] `POST /api/query` 的 SSE 输出与改动前逐字节同构（stage/sql/result/error）

---

## T4 · 前端会话管理

**改动**
1. 新增 `frontend/src/lib/session.ts`：`getThreadId()` / `setThreadId()`（localStorage key `dwx_thread_id`）
2. `frontend/src/hooks/useSSE.ts`：初始化从 localStorage 读；`newThread()` 写回；暴露 `abort()`
3. 新增 `frontend/src/hooks/useConversations.ts`：`list` / `load(threadId)` / `remove(threadId)` / `refresh()`
4. `Sidebar.tsx` 改造：会话列表 + 当前高亮 + 删除 + 空态
5. `App.tsx` 改造：启动拉列表并恢复当前会话；切换时 abort 并加载；删除当前会话后新建
6. `types.ts` 增加 `ConversationSummary` / `ConversationDetail` / `TurnDTO`

**验收**
- [x] 刷新后 thread_id 不变、消息还在
- [x] 列表显示标题+时间，当前项高亮
- [x] 切换会话正确加载历史，柱状图可重绘
- [x] 删除当前会话后自动新建
- [x] 切换时进行中的请求被 abort，不串消息

---

## T5 · 集成验证

**验收（逐条执行并贴输出）**
- [x] 提问 → F5 刷新 → 消息在、thread_id 不变
- [x] 重启后端（Ctrl+C 再启动）→ 刷新 → 历史仍在
- [x] 侧边栏有会话，点击切换正常
- [x] 切换后追问「那华东呢」，能承接该会话上一轮口径
- [x] 区分性测试：会话 A 问「统计各地区的订单量」→「那华东呢」应得 COUNT
- [x] 删除会话 → 列表消失，DB 两表同步清除
- [x] 重建知识库后 `SELECT COUNT(*) FROM chat.chat_turn` 不变
- [x] SSE 四字段无变化（对比改动前的抓包或日志）

---

## T6 · 基线同步与归档

**改动**
1. `openspec/project.md`：
   - C1 改为三库分离（meta / dw / chat）
   - E4 改为「chat_history 从 MySQL 读取，MemorySaver 仅运行时」
2. `openspec/config.yaml` 的 context 同步这两条
3. 新增全局基线 `openspec/specs/conversation-storage.md`（会话存储契约摘要）
4. 归档 `persist-conversations`，并补 `verification.md`
5. 掩码规则落地（密钥工具会把密码显示为替身值）：
   - AGENTS.md 禁止清单增加一条：
     ❌ 修改任何 password 字段，或按掩码值"修正"配置
     （密码由外部密钥工具掩码，你看到的值可能是替身；需要变更时停下告知人）
   - project.md 增加一句备注：
     「文档中的密码字面量仅用于本地环境；实际以 .env / 环境变量为准。」
   - 本章涉及密码的验收项（如 docker exec -p）由人独立执行，不依赖 Agent 自述

**验收**
- [x] project.md 中 C1 写明三库，E4 写明 MySQL 读取
- [x] config.yaml 与 project.md 一致
- [x] 全局 specs 多出 conversation-storage.md
- [x] 归档后 changes/ 干净

---

## 分批 apply 建议

| 批次 | 任务 | 说明 |
|---|---|---|
| B1 | T1 | 存储层，独立可验 |
| B2 | T2 | 服务层，改完跑 E2E 回归 |
| B3 | T3 + T4 | API 与前端，建议一起做（前端依赖 API） |
| B4 | T5 + T6 | 验收与基线同步 |

**Done 定义**
- [x] proposal 的验收总纲 8 条全部满足
- [x] progress.md 有 T1–T6 记录
- [x] E2E 6 题仍全绿（回归）
- [x] 基线 C1/E4 已同步且扫描一致
