## MODIFIED Requirements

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
