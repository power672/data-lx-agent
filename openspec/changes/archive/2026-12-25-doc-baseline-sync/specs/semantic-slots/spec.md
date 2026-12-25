## MODIFIED Requirements

### Requirement: 节点契约一致
节点契约一致 SHALL 保证 graph-manifest 声明的节点集合与 add_node 注册的节点一致。

#### Scenario: manifest 与实现一致
- **GIVEN** manifest 声明的节点集合（2026-12-24 为 18 个）
- **WHEN** 校验脚本
- **THEN** 与 add_node 名称集合一致（数量与名称都一致），否则退出码 1
