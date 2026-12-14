# 设计：session-ownership

## 1. 为什么用 404 而不是 403

`403` 等于告诉调用方「这个会话存在，只是你没权限」——那本身就是信息泄露，
可用于枚举他人 `thread_id`。`404` 让“不存在”与“无权限”不可区分。

## 2. 为什么历史 NULL 只给 hq

`chat` 库现有 33 个会话，全部无 `owner_id`，且没有任何字段能判定创建者
（实测：5 个前端 UUID + 28 个测试产物，均无用户标识）。
基线原文已写「无法判定创建者时视为不可访问」，故按不可访问处理。
`hq` 例外是为运维排查保留全貌可见。

## 3. 为什么首次写入才认领，且不自动认领已有 NULL

自动认领已有 NULL 会话等于允许抢占：任何知道 `thread_id` 的人都能把它变成自己的。
因此只在**首次创建**时写入归属；历史数据由 `scripts/claim_conversations.py`
显式认领，且必须指定 `thread_id` 或 `--all-null-to <user>`，没有默认全量行为。

## 4. 认领脚本用法

```bash
# 单个认领（无主 → 认领）；--as 为必填的执行者
uv run python scripts/claim_conversations.py --thread <thread_id> --user u-admin --as u-ops

# 单个转移（已归属 → 改归属），必须声明当前归属
uv run python scripts/claim_conversations.py --thread <thread_id> --user u-admin \
    --as u-ops --expect-owner u-store-b

# 批量：把所有无主会话归给某用户
uv run python scripts/claim_conversations.py --all-null-to u-admin --as u-ops --dry-run
# 去掉 --dry-run 才真正写入
```

只改 `owner_id`，不动 `title` / 时间戳 / 轮次。

`--expect-owner` 取代了早期的 `--force`：`--force` 是「无条件覆盖」开关，
只要记得加它就能改走任何人的会话，事后也无法区分「我以为它是无主的」与
「我知道它属于别人」。`--expect-owner` 强制调用方先读到实际值再写进去，
实际值不符即中止（退出码 2）——等价于一次乐观锁，把「意图」变成可校验的断言，
且断言同时写进 `WHERE owner_id = :expected`，并发下也不会出现「读到 A、写掉 B」。
批量模式不给该参数：它只碰 `owner_id IS NULL`，「全是 NULL」本身就是前置条件。

## 5. 检测器

| 检测器 | 实现 | 抓什么 |
|---|---|---|
| 审计归属 | `[AUDIT]` 记录增加 `thread_id` 与 `thread_owner` | 事后能回答"谁访问了谁的会话" |
| 拒绝计数 | `rejected_reason = not_owner` 纳入现有分类 | 越权尝试突增可见 |
| 越权测试 | A 读/写/删 B 的 thread → 404 | 归属确实生效 |

## 6. 迁移与回退

`scripts/migrate_add_owner.py`，幂等：先查 `information_schema`，
列已存在则跳过。两列均可 NULL，不需要回填，不影响现有读写路径。

正向：

```bash
uv run python scripts/migrate_add_owner.py --dry-run
uv run python scripts/migrate_add_owner.py
```

回退（可执行，不是描述）：

```bash
uv run python scripts/migrate_add_owner.py --down --dry-run
uv run python scripts/migrate_add_owner.py --down
```

`--down` 实际执行的三条 DDL（严格逆序）：

```sql
ALTER TABLE conversation DROP INDEX idx_owner;
ALTER TABLE conversation DROP COLUMN org_path_snapshot;
ALTER TABLE conversation DROP COLUMN owner_id;
```

回退顺序固定为 索引 → `org_path_snapshot` → `owner_id`：
索引依赖 `owner_id`，先删列会被 MySQL 拒绝（`Cannot drop column needed in an index`）。
`--up` 与 `--down` 互斥，同时给出直接报错退出（退出码 2）。

`DOWN_STEPS` 与 `COLUMNS`/`INDEX` 的对称性由
`tests/test_migration_symmetry.py` 守护——加列忘同步回退会立刻测试失败，
而不是等到某天 `--down` 静默少删一列（它会打印"目标结构已达成"，
因为它的世界里本就没有那一列）。

已演练（2026-12-14）：6 列 → 4 列 → 6 列，
33 会话 / 50 轮数据全程未变。

## 7. 认领审计的边界

认领脚本（`scripts/claim_conversations.py`）真正执行 `UPDATE` 后写一条
`outcome="claim"` 的 `[AUDIT]` 记录，字段为：

| 字段 | 值 | 含义 |
|---|---|---|
| `user_id` | `--as` 的值 | 声明是谁做的 |
| `role` | `"hq"` | 系统无 admin 角色，认领是 hq 的管理动作 |
| `store_count` / `sql_hash` | `0` / `None` | 认领不查数、不执行业务 SQL |
| `thread_id` | 被操作会话 | 操作对象 |
| `thread_owner` | 变更后归属 | 结果 |
| `previous_owner` | 变更前归属（原本无主为 `None`） | 能区分「认领」与「转移」 |

**这条审计不构成合规级证据**，原因有三：

1. **执行者由调用方自报**。`--as u-ops` 只是脚本被要求写进日志的字符串，
   脚本不验证「当前是谁在运行它」。任何能执行该脚本的人都能填任意值。
   它能回答「操作声明为谁所为」，不能回答「实际是谁所为」。
2. **日志不落库、可被篡改**。审计走 `logger.info`，落在应用日志文件里，
   没有写库、没有签名、没有链式摘要。拿到日志文件写权限的人可以删改，
   事后无法证明「这条记录没被动过」。
3. **没有前置鉴权**。脚本直连 chat 库，绕过 HTTP 层，因而不经
   `get_identity` / `_can_access`。它靠「能连库」而不是「有权限」来判断
   可否执行——数据库凭据本身才是这里的事实权限边界。

**判断标准**（当前可用的证据强度）：足以回答「这次变更是否被声明过、
变更前后的归属是什么、由哪次运行产生」；不足以回答「谁真正执行了、
记录是否完整未被删改」。因此它适用于**内部运维复盘与误操作追责**，
不适用于对外举证、合规审计、司法场景。

**升级触发条件**（出现任一条即应把审计落库，见
`openspec/roadmap/11-进度总览.md` 的「待升级项与触发条件」）：
需要对外举证、存在多方运维主体、或出现归属争议需要独立第三方确认。

