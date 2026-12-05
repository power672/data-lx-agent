# Spec: S1 会话存储层（chat 库）

## 需求 1 · 独立数据库

**Given** MySQL 已启动
**When** 执行建库脚本
**Then** 存在数据库 `chat`（utf8mb4），且 `conversation` / `chat_turn` 两张表已创建

- 建库脚本：`data-lx-agent/mysql/init/03-chat-db.sql`（`CREATE DATABASE IF NOT EXISTS chat ...`）
- 建表由应用启动时 `create_all` 完成（幂等），不与 meta 库共用 Base
- 已有容器需手动执行一次建库命令（init 目录只在空数据目录生效）

## 需求 2 · 连接配置

- `conf/app_config.yaml` 新增 `db_chat` 段（host/port/user/password/database=chat）
- `app/conf/app_config.py` 的 `AppConfig` 增加 `db_chat: DBConfig`
- 新增 `chat_mysql_client_manager` 全局单例，与 meta/dw 同构
- lifespan 中 init 与 close 都要覆盖它

## 需求 3 · 数据访问契约

`ChatRepository` 必须提供：

| 方法 | 语义 |
|---|---|
| `ensure_tables()` | 幂等建表 |
| `get_or_create_conversation(thread_id, title)` | 不存在则插入 |
| `list_conversations(limit=50)` | 按 updated_at 倒序，返回 thread_id/title/updated_at/turn_count |
| `get_turns(thread_id)` | 按 turn_no 升序返回全部轮次 |
| `get_recent_turns(thread_id, limit=5)` | 取最近 5 轮，供 chat_history 使用 |
| `add_turn(thread_id, query, sql, result, error)` | turn_no 自动递增，同时更新 conversation.updated_at |
| `delete_conversation(thread_id)` | 先删 chat_turn 再删 conversation，同一事务 |

## 需求 4 · 隔离性

**Given** 执行知识库重建（`build_meta_knowledge`，内部会 truncate meta 的 4 张表）
**When** 重建完成
**Then** `chat` 库的会话数据一条不少

## 验收标准

- [ ] `chat` 库与两张表存在，字段与 design.md 一致
- [ ] 空表时 `list_conversations()` 返回 `[]` 而不是 None
- [ ] `add_turn` 连续调用，turn_no 递增且唯一约束生效
- [ ] `delete_conversation` 后两张表均无该 thread 记录
- [ ] 重建知识库后会话数据不变
