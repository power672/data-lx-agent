# Design: 会话持久化

## 决策记录

### D1 · chat_history 改从 MySQL 读，MemorySaver 降级为运行时

- 备选：A 继续用 MemorySaver 做主存 + 异步双写 / B MySQL 唯一真相（选 B）
- 理由：MemorySaver 是进程内存，多 worker / 重启即失效；双写方案在重启后仍会丢上下文，等于假持久化
- 代价：`project.md` 的 E4 必须改写；`MemorySaver` 仍保留在 `graph.compile(checkpointer=...)`，因为去掉它要改图结构，风险大于收益
- 重新评估触发条件：将来要支持分布式 worker 时，再考虑自定义 checkpointer

### D2 · 会话数据独立成 `chat` 库，而不是塞进 `meta`

- 理由一（安全）：`MetaKnowledgeService.build()` 会 `truncate_all` meta 的 4 张表，会话一旦误入该库，重跑知识库就会清空用户历史
- 理由二（边界）：C1 的语义是"按数据职责分库"，会话不是元数据
- 代价：`project.md` 的 C1 要改成三库；`docker-compose` 的 init 目录多一个建库脚本；`app_config` 多一段 `db_chat`

### D3 · 存 `chat_turn`（一问一答一行），而不是 `message`（角色行）

- 备选：A 像聊天软件那样存 user/assistant 两行 / B 一问一答合成一行（选 B）
- 理由：本项目的"一轮"就是"一个问题 + 一条 SQL + 一个结果"，前端渲染单元也是它；用两行就需要按 id 配对，SQL 变复杂且易错
- 代价：将来若出现系统消息、工具消息，需要再演进表结构（可接受）

### D4 · 不存进度 stage，恢复时显示为「已完成」

- 理由：stage 是过程态，没有重放价值；恢复时把 11 步折叠成一条"历史会话"即可
- 代价：用户回看历史时看不到当时的逐步进度（可接受）

### D5 · 删除用物理删除 + 级联

- 理由：本地单用户，无审计需求；软删除会引入 `deleted_at` 过滤，所有查询都要记得加条件，容易漏
- 代价：误删不可恢复（前端加二次确认）

## 表结构设计

```sql
CREATE TABLE conversation (
  thread_id  VARCHAR(64) PRIMARY KEY,
  title      VARCHAR(100) NOT NULL DEFAULT '',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_updated (updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE chat_turn (
  id          BIGINT AUTO_INCREMENT PRIMARY KEY,
  thread_id   VARCHAR(64) NOT NULL,
  turn_no     INT NOT NULL,
  query       TEXT NOT NULL,
  sql_text    MEDIUMTEXT NULL,
  result_json MEDIUMTEXT NULL,
  error_text  TEXT NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_thread_turn (thread_id, turn_no),
  KEY idx_thread (thread_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

- `result_json` 存序列化后的结果数组，用于恢复时重绘图表（P9）
- `uk_thread_turn` 保证同一会话的轮次号唯一，重复写会失败而不是产生脏数据

## 写入时序

```
请求进入
  → 读最近 5 轮（chat_turn）拼 chat_history
  → 跑图，边跑边记 sql / result / error
  → 流结束（正常或异常）
  → 写 chat_turn（turn_no = 当前最大 + 1）
  → 若 conversation 不存在，先插入（title = 首轮问题前 20 字）
```

## 风险矩阵

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| 现有容器没有 chat 库 | 高 | 中 | T1 提供手动执行命令 |
| 写库在 finally 中执行，客户端断开也会写 | 中 | 低 | 无 sql 且无 error 时跳过写入 |
| 前端切换会话时旧请求仍在跑 | 中 | 中 | 切换前 abort |
| 历史恢复后图表不渲染 | 低 | 中 | result_json 存的是原始数组，前端复用 analyzeResult |

## 已知限制（本变更不解决）

- 结果中的 Decimal（真实数仓 SUM(DECIMAL)）经 default=str 后变为字符串，
前端 analyzeResult 会把它判为维度列，导致柱状图降级为表格。
mock 数仓 order_amount 为 float，暂不触发。
计划在「接入真实数仓」的变更中统一做 Decimal→float 归一化。
