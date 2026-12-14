# Proposal

## Why

会话接口完全没有归属校验。`GET /api/conversations` 返回全库会话，
`GET/DELETE /api/conversations/{thread_id}` 对任意 thread 生效——
任何已登录用户都能列出、读取、删除别人的会话。

实查 chat 库：33 个会话、50 轮，`conversation` 表只有
`thread_id / title / created_at / updated_at` 四列，**没有 owner_id**。
其中 5 个是前端生成的 UUID 会话，28 个是测试产物（`smoke-1`、`acc-*`、`*-e2e-*` 等）。

`conversation-storage` 的「归属契约」要求按 `owner_id` 隔离，一直未实现。

## What Changes

### 1. 表结构

`chat.conversation` 增加两列：

- `owner_id VARCHAR(64) NULL`：归属用户；NULL 表示无主（历史数据与测试产物）
- `org_path_snapshot VARCHAR(200) NULL`：创建时的辖域快照，用于审计

不加表（基线限定 chat 库只有 `conversation` / `chat_turn` 两张表）。

### 2. 接口归属校验

三个接口全部要求身份（复用 M1b-1 的 `get_identity`）：

- `GET /api/conversations`：只返回 `owner_id = 当前用户` 的会话；
  hq 角色可看全部（按 role 判定，非硬编码）
- `GET /api/conversations/{thread_id}`：`owner_id` 不匹配或为 NULL → **404**
- `DELETE /api/conversations/{thread_id}`：同上，404

**用 404 而非 403**，不泄露会话是否存在。

### 3. 写入时认领

`/api/query` 首次写入某 thread 时，若 `owner_id` 为 NULL 且该 thread 不存在，
写入 `owner_id = 当前用户` 与 `org_path_snapshot`。
已存在的 NULL 会话不被自动认领（避免抢占）。

### 4. 认领脚本

`scripts/claim_conversations.py`：把指定 thread 归给指定 user_id，
或按 `--all-null-to <user>` 批量归属。只改 `owner_id`，不动其它列。

### 5. 三个检测器

- 审计记录增加 `thread_id` 与 `thread_owner`，归属决策可追溯
- 新增拒绝原因 `not_owner`；日志按 `rejected_reason` 计数，拦截异常突增可见
- 越权测试：A 用户读 B 用户的 thread → 404

## What Does Not Change

- 不回填 33 个历史会话的 `owner_id`（保持 NULL）
- 不删除任何历史会话
- 不改 SSE 四字段与已登记的两个 L1 字段
- 不改行级/列级/指标级权限

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 未带 token 调三个接口 | 全部 401 |
| 2 | A 用户 `GET` B 用户的 thread | 404，且文案不透露存在性 |
| 3 | A 用户 `DELETE` B 用户的 thread | 404，B 的会话仍在 |
| 4 | A 用户的列表 | 不含 B 用户的会话 |
| 5 | hq 角色的列表 | 含全部会话 |
| 6 | 新建会话后 `owner_id` | 等于当前 user_id |
| 7 | 审计记录 | 含 `thread_id` 与 `thread_owner` |
| 8 | 认领脚本 | 能把 NULL 会话归给指定用户 |
| 9 | 现有 18 条评测 | 18/18 不退化 |
| 10 | 探针六条 + 自检 | 全 PASS |

## Risks

| 风险 | 对冲 |
|---|---|
| 加列影响现有查询 | 两列均可 NULL，只读路径不变 |
| 给 33 个 NULL 会话误加归属 | 脚本只按显式 thread_id 或显式 --all-null-to 生效，无默认全量 |
| 前端拿不到别人的会话导致体验变化 | 这是目标行为；README 与前端说明同步 |
