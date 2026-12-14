# Tasks

> 本文件是本变更唯一的工作清单。每完成一项立即打勾，不再另建临时清单。
> 归档后随变更进入 `archive/`，不再维护。

## 1. 表结构

- [x] 1.1 `chat.conversation` 加 `owner_id VARCHAR(64) NULL`
- [x] 1.2 `chat.conversation` 加 `org_path_snapshot VARCHAR(200) NULL`
- [x] 1.3 ORM 模型 `Conversation` 增加两个字段
- [x] 1.4 迁移脚本 `scripts/migrate_add_owner.py`（幂等 + --dry-run）

## 2. 调用方适配（先做：否则接口改完测不了）

- [x] 2.1 新建 `frontend/src/lib/apiFetch.ts`
      做法：读 localStorage['token'] → 退回 import.meta.env.VITE_DEV_TOKEN；
      自动加 Authorization；401 统一 console.warn
- [x] 2.2 `useConversations.ts` 三处 fetch 改用 apiFetch
- [x] 2.3 `useSSE.ts` 改用 apiFetch
      做法：EventSource 不支持自定义 header。先确认当前实现：
      若是 fetch+stream → 换 apiFetch；
      若是 EventSource → 改为 fetch + ReadableStream 读流
- [x] 2.4 `scripts/smoke_query.py` 支持 `--token`
      做法：缺省读环境变量 SMOKE_TOKEN；都没有则提示用 mint_token 签
      验证：带 token 跑一次成功
      ⚠️ 测会话接口请用 `mint_token --persona hq_admin` 签的 token——
      33 个历史会话 owner_id 全为 NULL，非 hq 角色看什么都是 404

## 3. 路由鉴权结构测试（防"新接口忘加鉴权"）

- [x] 3.1 新建 `tests/test_route_auth.py`
      做法：遍历 app.routes，非 PUBLIC_ROUTES 必须挂 get_identity
      PUBLIC_ROUTES 里每项必须真实存在（防白名单过期）
- [x] 3.2 阳性对照：临时去掉某端点的鉴权 → 测试必须 FAIL → 改回
      验证：贴出 FAIL 的那次输出

## 4. 迁移回退

- [x] 4.1 `migrate_add_owner.py` 增加 `--down`（逆序 DROP，幂等，支持 --dry-run）
- [x] 4.2 实际演练 up → down → up，确认最终 6 列且数据仍 33 行

## 5. 接口归属校验

> 本组完成后、7.x 认领脚本落地前，历史会话对所有非 hq 角色不可见。
> 自测请用 hq token，否则会误判为接口故障。

- [x] 5.1 三个会话接口挂 `get_identity` 依赖
- [x] 5.2 `list_conversations` 按 owner 过滤；`hq` 不过滤
- [x] 5.3 `get_conversation` 校验 owner，不匹配或 NULL → 404
      ⚠️ 用 TestClient + 两份 token（owner / 非 owner）写成自动化断言，
      完成后把 tasks.evidence.yaml 里本项的 check 从 manual 改为
      pytest_collects（路径 data-lx-agent/tests/test_owner_scope.py）
- [x] 5.4 `delete_conversation` 同上
      ⚠️ 用 TestClient + 两份 token（owner / 非 owner）写成自动化断言，
      完成后把 tasks.evidence.yaml 里本项的 check 从 manual 改为
      pytest_collects（路径 data-lx-agent/tests/test_owner_scope.py）
- [x] 5.5 `/api/query` 复用已存在 thread_id 时校验归属，不匹配 → 404 且不写入
      ⚠️ 用 TestClient + 两份 token（owner / 非 owner）写成自动化断言，
      完成后把 tasks.evidence.yaml 里本项的 check 从 manual 改为
      pytest_collects（路径 data-lx-agent/tests/test_owner_scope.py）
- [x] 5.6 仓储方法支持按 owner 查询

## 6. 写入认领

- [x] 6.1 `_persist_turn` 首次创建会话时写 `owner_id` 与 `org_path_snapshot`
- [x] 6.2 已存在的 NULL 会话不被自动认领

## 7. 认领脚本

- [x] 7.1 `scripts/claim_conversations.py`：按 `--thread` 认领
- [x] 7.2 支持 `--all-null-to <user>` 批量
- [x] 7.3 支持 `--dry-run`
- [x] 7.4 改归属必须声明当前归属：`--expect-owner <user>` 取代原 `--force`
      当前归属与声明不符 → 中止退出 2；不给该参数时已归属会话报错并提示
      补 `--expect-owner <当前归属>`；`--all-null-to` 不接受该参数
- [x] 7.5 新增必填 `--as <user_id>`：管理操作必须声明执行者，缺省退出 2
- [x] 7.6 真正执行 UPDATE 后写 `[AUDIT]`（`outcome="claim"`，含
      `thread_id` / `thread_owner` / `previous_owner`）；`--dry-run` 不写审计

## 8. 检测器

- [x] 8.1 审计记录增加 `thread_id` 与 `thread_owner`
- [x] 8.2 新增拒绝原因 `not_owner`
- [x] 8.3 越权测试：A 读 B 的 thread → 404
- [x] 8.4 越权测试：A 删 B 的 thread → 404 且数据仍在

## 9. 产物与回退文档

- [x] 9.1 `.gitignore` 加 `eval/results/*.json`（路径相对 data-lx-agent/）
- [x] 9.2 design.md §6 补可执行回退步骤（三条 DROP）

## 10. 验收

- [x] 10.1 proposal 的 10 条验收逐条跑通
- [x] 10.2 全量评测 18/18 不退化
- [x] 10.3 pytest 全量通过
- [x] 10.4 探针六条 + 自检 PASS
- [ ] 10.5 归档
