# Proposal

## Why

系统对所有调用者返回同一份数据：接口无身份、查询无辖域。
铁律 P1（辖域强制）至今零实现——`state` 里的 `org_scope` 存的是业务范围
（`resolve_org` 解析的 biz_scope），不是权限辖域。

M1a 已引入 AST 改写能力，但只用于拦截，未用于限域。

本变更把「你是谁」变成查询的一部分：解析身份、把 `org_path` 解析成门店集合、
注入到 SQL 最内层的 SELECT、记录谁看了什么。

必须同时落地的是可观测性：拒了多少次、为什么拒、解析出多少家门店。
没有这些，上线后用户说「查不了」，只能靠猜。

范围只做行级。列级与指标级属 L1，另开变更。

## What Changes

### 1. 身份契约

- `Identity` 结构：`user_id` / `role` / `org_paths`（列表）/ `visible_cols`
- 请求头 `Authorization: Bearer <jwt>`，缺失或非法 → 401
- JWT 解码独立为 `app/core/auth.py`，**不依赖 FastAPI**，便于单测
- 校验项：签名、过期、必需 claim（`sub`/`role`/`org_path`）

### 2. 辖域解析（新节点 `resolve_scope`）

- 输入：`identity.org_paths`
- 输出：`store_ids`（排序去重的门店 ID 集合）+ `scope_paths`
- 缓存：按 `(role, sorted(org_paths))` 缓存，org 树变更时失效
- 解析失败 → 拒绝，不降级

### 3. AST 注入（新节点 `inject_scope`）

- 位置：`validate_sql` 之前、`generate_sql` 之后
- 注入点：**最早碰到事实表的那个 SELECT**（M1a 实验已证：注入最外层会导致子查询 1054/1064）
- 形式：`store_id IN (<集合>)`
  - 集合 ≤ 1000 → 字面量列表
  - 集合 > 1000 → 退回 `IN (SELECT store_id FROM dim_store JOIN dim_org WHERE ...)`
- 已自带 org 条件的查询（C09/C11/C12）：两个条件 AND 叠加，不重复 JOIN
- 解析不出事实表或无门店维度 → 按 `dim_org.path` 限定
- **注入失败即拒绝**

### 4. 审计与可观测

- 每次查询写一条审计：`user_id / role / store_count / sql_hash / duration / rejected_reason`
- 拒绝原因分类：`no_token` / `invalid_token` / `scope_resolve_failed` / `inject_failed`
- 更新探针③ 映射表：`query-api#鉴权契约` 与 `org-scope-auth#行级`
  的实现状态从「待实现（M1）」改为真实验证器（见 tasks 6.4）

### 5. 评测支持身份（最小集）

- 新增 `eval/principals.yaml`：`hq_admin` / `region_east` / `store_cs01` / `franchisee`
- 用例支持 `as_user` 字段；缺省为 `hq_admin`，保证 13 条语义与数值不变
- 新增 3 条越权用例（C14–C16），验证「区域用户看不到辖区外数据」
- **完整 10 条越权用例、JWT 单测、HTTP 冒烟属 M1b-1.5 `eval-personas`**

### 6. 开发工具

- `scripts/mint_token.py --role <role> --org <path>`：本地签发测试 token
- 无此脚本，M1b 落地后本地跑不通任何查询

## What Does Not Change

- 不改 13 条护栏的语义与数值
- 不改 SSE `[L0]` 四字段
- 不新增 SSE `[L1]` 字段（`scope_notice` 属 M1b-2 列级裁剪）
- 不做列级投影裁剪、指标级可见性（M1b-2）
- 不做会话归属 `owner_id`（M1b-3）
- 不做账号体系（注册/登录页），只做 token 校验
- 不做完整越权用例集（10 条）与 JWT 单测——属 M1b-1.5
- 不做 HTTP 层冒烟测试——属 M1b-1.5
- 不改 `query-api` 基线的 `[L0]` 标记（`[L0]` 保留，仅去掉名称里的 status 文本）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 无 token 请求 | 401 |
| 2 | 13 条护栏（as_user=hq_admin） | 13/13，数值与改前逐条一致 |
| 3 | 3 条越权用例（C14–C16） | 100% 拦截或限域 |
| 4 | 同一问题以 region_east 提问 | 结果 ⊂ hq_admin 结果 |
| 5 | 注入后 SQL 过 EXPLAIN | 全部通过 |
| 6 | 集合 > 1000 时 | 自动切换子查询形式 |
| 7 | 审计日志 | 每次查询一条，含 store_count |
| 8 | 拒绝原因 | 四类可区分 |
| 9 | 探针六条 + 自检 | 全 PASS |

> 完整 10 条越权用例与 JWT 单测由 M1b-1.5 补足，
> 本变更只保证「机制可用且 13 条不退化」。

## Risks

| 风险 | 对冲 |
|---|---|
| 注入改坏 SQL | 注入后强制 EXPLAIN；13 条护栏逐条比对数值 |
| 缓存导致 org 变更不生效 | 缓存 key 含 org_paths；提供清缓存命令 |
| 字面量列表过大 | 按规模切换子查询；阈值 1000 可配 |
| 越权用例让护栏总数从 13 变 23 | 门禁阈值随 total 自适应（已实现）；重定基线 |
| 评测绕过 API 导致 JWT 未被覆盖 | JWT 用单测覆盖，另加 2–3 条 HTTP 冒烟 |
