## ADDED Requirements

### Requirement: 身份与辖域解析
服务端 SHALL 从 `Authorization` 解出身份，并把 `org_paths` 解析为门店 ID 集合，
供后续注入使用；解析失败即拒绝。

#### Scenario: 无 token 被拒
- **WHEN** 请求缺少 `Authorization` 头
- **THEN** 返回 401，且不进入任何召回或生成节点

#### Scenario: token 非法被拒
- **WHEN** token 签名错误、已过期或缺必需 claim
- **THEN** 返回 401，且不记录为正常查询

#### Scenario: 辖域解析失败即拒
- **WHEN** `org_paths` 无法解析出任何门店
- **THEN** 拒绝执行，原因记为 `scope_resolve_failed`

### Requirement: 越界问询显式拒绝
`resolve_org` SHALL 在识别出问询组织后，比对该组织所辖门店与调用者辖域；
完全不相交时拒绝执行，不得生成 SQL 后靠谓词返回空结果。

#### Scenario: 问询范围与辖域完全不相交
- **WHEN** 问句点名的组织能解析出门店，且与 `store_ids` 交集为空
- **THEN** 置 `fatal_error` 并终止，原因为「问询范围超出你的权限，请缩小到你可见的区域」

#### Scenario: 部分重叠照常执行
- **WHEN** 问询组织门店与辖域有交集但不相等
- **THEN** 不拒绝，交由 `inject_scope` 注入辖域后自然限域

#### Scenario: 全国类问题不做检查
- **WHEN** 问句未点名任何组织（如「全国销售额」）
- **THEN** 跳过交集检查，直接进入后续节点

### Requirement: 行级注入规则
`inject_scope` 节点 SHALL 把 `store_id` 限定谓词注入到最早涉及事实表的 SELECT；
注入失败即拒绝，不得降级放行。

#### Scenario: 注入到最内层 SELECT
- **WHEN** 查询含子查询或 CTE，且事实表在内层
- **THEN** 谓词注入到该事实表所在的 SELECT，而非最外层

#### Scenario: 集合规模切换
- **WHEN** 解析出的门店集合超过 1000 个
- **THEN** 使用 `IN (SELECT ...)` 子查询形式，而非字面量列表

#### Scenario: 已有 org 条件时叠加
- **WHEN** 查询本身已含 `dim_org.path` 条件
- **THEN** 注入条件与其 AND 叠加，且不重复 JOIN 同一张表

#### Scenario: 注入后必须可执行
- **WHEN** 注入完成
- **THEN** 改写后的 SQL 必须通过 EXPLAIN，否则拒绝执行

### Requirement: 致命错误不可被覆盖
任何节点置 `fatal_error` 后，后续节点 SHALL NOT 清除该字段；
路由 MUST 立即终止，不得进入召回、生成或执行阶段。

#### Scenario: 辖域缺失即终止
- **WHEN** 身份为空或辖域解析失败
- **THEN** 置 `fatal_error` 并终止，不调用 LLM、不查库、不执行 SQL

#### Scenario: 下游不得覆盖
- **WHEN** 上游已置 `fatal_error`
- **THEN** 后续节点返回值不得产生清除效果，校验节点只处理自身产生的可重试 `error`

#### Scenario: 可重试错误与致命错误分离
- **WHEN** SQL 校验失败（可重试）
- **THEN** 写 `error` 而非 `fatal_error`，重试循环可继续
