## MODIFIED Requirements

### Requirement: 鉴权契约 [L0]
服务端 SHALL 从 `Authorization: Bearer <jwt>` 解出 `sub` / `role` / `org_path` / `cols`，
缺失或非法时返回 401；`scope` 字段若提供，必须是身份辖域的子集。

#### Scenario: 正常 token
- **WHEN** 请求带有效 JWT
- **THEN** 解出身份并写入请求上下文，供后续节点使用

#### Scenario: 缺失凭据被拒
- **WHEN** 请求头缺失 `Authorization`
- **THEN** 返回 401，不返回任何业务数据

#### Scenario: scope 越界即拒
- **WHEN** 请求体 `scope` 不是身份辖域的子集
- **THEN** 拒绝请求并返回可读原因

## RENAMED Requirements

- FROM: `### Requirement: 鉴权契约（status: 待实现（M1）） [L0]`
- TO: `### Requirement: 鉴权契约 [L0]`