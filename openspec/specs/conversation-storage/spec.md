# 主基线契约 · 会话存储（chat 库）

> 落地 project.md 约束 C1（三库分离）与 E4（chat_history 来自 MySQL）。所有会话读写必须遵守。

## Purpose
会话存储 SHALL 把会话与轮次记录在独立 chat 库中，并按归属校验与最近 5 轮读取规则，
让多轮问数有稳定、可隔离、不串号的历史来源。

## Requirements

### Requirement: 存储位置
存储位置 SHALL 使用独立 MySQL 库 `chat`，与 `meta`、`dw` 物理隔离，且只含两张表。

- 独立 MySQL 库 `chat`，与 `meta`（元数据）、`dw`（数仓只读）物理隔离
- 两张表：`conversation`、`chat_turn`

#### Scenario: 读写只落 chat 库
- **WHEN** 会话被读取或写入
- **THEN** 只访问 `chat` 库，不向 `meta` 或 `dw` 写入任何会话数据

### Requirement: 表契约
表契约 SHALL 定义两张表的字段、主键与唯一键。

- `conversation`：`thread_id` 主键、`title`、`owner_id`（v2 新增）、`created_at`、`updated_at`
- `chat_turn`：`(thread_id, turn_no)` 唯一；`query` / `sql_text` / `result_json` / `error_text`
- `result_json` 是 JSON 数组字符串，序列化时带 `default=str` 兜底 Decimal

#### Scenario: 轮次唯一
- **WHEN** 同一 `thread_id` 下写入重复的 `turn_no`
- **THEN** 唯一键冲突，不会产生两条同号轮次

### Requirement: 归属契约 [L0]
归属校验 SHALL 比对 `owner_id` 与当前用户，不一致时按 404 处理而不暴露存在性。
- `chat.conversation` 含 `owner_id` 与 `org_path_snapshot`，均可为 NULL
- 读取、删除、续写均校验归属：不匹配即 `404`，不得用 `403`
- 列表只返回本人会话；`hq` 角色可见全部
- 历史 `owner_id` 为 NULL 视为无主：非 `hq` 一律 `404`
- 新 `thread_id` 首次写入时记录 `owner_id` 与 `org_path_snapshot`；
已存在的 NULL 会话不被自动认领
- 归属拒绝记 `rejected_reason = not_owner`
#### Scenario: 越权读取返回 404
- **WHEN** 当前用户读取他人的 `thread_id`
- **THEN** 返回 `404`，不返回 `403`，不泄露会话是否存在
#### Scenario: owner_id 为空的历史数据
- **WHEN** 历史数据的 `owner_id` 为 NULL 且当前角色不是 `hq`
- **THEN** 视为不可访问，返回 `404`
#### Scenario: 列表只含自己的会话
- **WHEN** 非 `hq` 角色请求会话列表
- **THEN** 只返回 `owner_id` 等于当前用户的会话
#### Scenario: 续写他人会话被拒
- **WHEN** 当前用户用他人的 `thread_id` 调用 `/api/query`
- **THEN** 返回 `404`，且不写入任何轮次
#### Scenario: 首次写入自动归属
- **WHEN** 当前用户用新的 `thread_id` 发起查询
- **THEN** 会话记录写入其 `owner_id` 与 `org_path_snapshot`

### Requirement: 读取契约
读取契约 SHALL 以 MySQL 为 `chat_history` 唯一来源，取最近 5 轮。

- `chat_history` = 最近 5 轮（query + sql），唯一来源是 MySQL
- MemorySaver 仅作图运行时状态，不得再作为历史来源

#### Scenario: 历史只来自 MySQL
- **WHEN** 需要注入多轮历史
- **THEN** 从 MySQL 取最近 5 轮（query + sql），不从 MemorySaver 取历史

### Requirement: 写入契约
写入契约 SHALL 在流结束后写入，写库失败只记日志，不影响已进行的 SSE。

- 流结束后写入；写库失败只记日志，不影响 SSE
- 客户端断开且既无 sql 也无 error 时不写
- 首轮自动建 conversation，`title` = 问题前 20 字

#### Scenario: 写库失败不影响 SSE
- **WHEN** 流结束后写库失败
- **THEN** 只记日志，SSE 已推送内容不受影响

#### Scenario: 空轮次不写
- **WHEN** 客户端断开且本轮既无 sql 也无 error
- **THEN** 不落库，不产生空轮次记录

#### Scenario: 首轮自动建会话
- **WHEN** 某 `thread_id` 的首轮结束
- **THEN** 自动创建 `conversation`，`title` 取问题前 20 字

### Requirement: API 契约
API 契约 SHALL 提供会话查询与删除接口，且不得改动 `/api/query` 的 SSE 四字段。

- `GET /api/conversations`、`GET /api/conversations/{thread_id}`、`DELETE /api/conversations/{thread_id}`
- 不得改变 `/api/query` 的 SSE 四字段契约

#### Scenario: 会话接口可用
- **WHEN** 调用三个会话接口之一
- **THEN** 按契约返回列表/详情/删除结果，且 `/api/query` 的 SSE 四字段保持不变

### Requirement: 前端契约
前端契约 SHALL 用固定 localStorage 键保存会话标识，并在切换前中止进行中的请求。

- localStorage 键：`dwx_thread_id`
- 刷新恢复、切换会话前先 abort 进行中的请求

#### Scenario: 切换会话先 abort
- **WHEN** 用户切换到另一个会话
- **THEN** 先 abort 进行中的请求，再用 `dwx_thread_id` 恢复目标会话

### Requirement: 已知限制
已知限制 SHALL 如实登记，不得把降级表现当作正常能力。

- 真实数仓 DECIMAL 经 default=str 变字符串，`analyzeResult` 会判为维度列，图表降级为表格
- `DECIMAL` 经 `default=str` 变字符串；前端 `isNumeric` 需将数字字符串视为度量，否则图表降级为表格。
- 知识库重建（truncate meta）期间发起的查询可能短暂失败（meta 表为空）

#### Scenario: DECIMAL 走字符串
- **WHEN** 数仓返回 DECIMAL 并经 `default=str` 序列化
- **THEN** 前端需把数字字符串视为度量，否则图表降级为表格（已知限制，非缺陷修复范围）
