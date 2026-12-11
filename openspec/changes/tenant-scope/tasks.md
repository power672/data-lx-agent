# Tasks

## 1. 身份

- [x] 1.1 新建 `app/core/auth.py`：`decode_token(token) -> Identity`，不依赖 FastAPI
- [x] 1.2 `Identity` 结构定义（user_id / role / org_paths / visible_cols）
- [x] 1.3 新增 `tests/test_auth.py`：签名错 / 过期 / 缺 claim / 非法 alg / 正常
- [x] 1.4 API 层加依赖：解析 `Authorization`，缺失或非法返回 401
- [x] 1.5 `state` 增加 `identity` 字段

## 2. 辖域解析

- [x] 2.1 新建 `app/agent/nodes/resolve_scope.py`：org_paths → store_ids
- [x] 2.2 按 (role, sorted(org_paths)) 缓存，提供失效入口
- [x] 2.3 解析失败 → 返回 error，不降级
- [x] 2.4 注册节点并同步 `graph-manifest.yaml`

## 3. AST 注入

- [x] 3.1 新建 `app/agent/nodes/inject_scope.py`
- [x] 3.2 定位最早事实表 SELECT（复用 M1a 的 find_ancestor 思路）
- [x] 3.3 `store_id IN (集合)` 注入；≤1000 字面量，>1000 子查询
- [x] 3.4 已有 org 条件时 AND 叠加，不重复 JOIN
- [x] 3.5 注入失败即拒绝；注入后强制 EXPLAIN
- [x] 3.6 单测：单层 / 子查询 / CTE / 已有 org 条件 / 大集合切换

## 4. 审计与可观测

- [x] 4.1 审计写入（user_id / role / store_count / sql_hash / duration / rejected_reason）
- [x] 4.2 四类拒绝原因

## 5. 评测支持（最小集）

- [x] 5.1 新建 `eval/principals.yaml`（4 个 persona）
- [x] 5.2 `run_eval.py` 支持 `as_user`，缺省 hq_admin
- [x] 5.3 新增 3 条越权用例（C14–C16），各自声明 persona
- [x] 5.4 13 条护栏数值与改前逐条一致

## 5b. 越界问询显式拒绝

- [x] 5b.1 `resolve_org` 做辖域交集检查，完全不相交即 `fatal_error`
- [x] 5b.2 `resolve_org → resolve_time` 改为条件边，命中致命错误立即终止
- [x] 5b.3 C15 改为 `judge: refused`，去掉 `known_fail`
- [x] 5b.4 补 2 条单测（不相交 / 有交集）

## 6. 工具与文档

- [x] 6.1 `scripts/mint_token.py --role --org`
- [x] 6.2 更新 `AGENTS.md` 验证命令与当前状态
- [x] 6.3 同步 `11` 与 `README`
- [x] 6.4 更新 `check_contracts.py` 探针③ 映射表两条：
      `query-api#鉴权契约` → `"单测 test_auth + 越权用例 C14–C16"`
      `org-scope-auth#行级` → `"13 条护栏 + 越权 C14–C16 + 注入后 EXPLAIN"`
- [x] 6.5 跑 `--self-test` 确认探针自检仍 PASS

## 7. 验收

- [x] 7.1 proposal 的 9 条验收逐条跑通（原 10 条减去 JWT 单测那条）
- [x] 7.2 探针③ 映射表两条已更新，且 `--self-test` PASS

## 移交 M1b-1.5（eval-personas）

- 完整 10 条越权用例（C14–C23）
- JWT 解码单测 6–8 条（过期 / 签名错 / 缺 claim / 非法 alg）
- 2–3 条 HTTP 冒烟（无 token → 401）
- 更新 `conversation-storage#归属契约` 的探针映射（属 M1b-3，此处仅登记）
