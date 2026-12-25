## MODIFIED Requirements

### Requirement: 用例集
用例集 SHALL 由 `eval/cases_chain.yaml` 定义，覆盖查询链路（`chain`）与权限辖域（`scope`）两类。

每条用例 SHALL 含 `id` / `category` / `judge` / `question` / `as_of`，
且 `id` 全局唯一；除 `refused` 类外还必须含 `gold_sql`。
`as_of` 逐条声明，用于锚定相对时间表达式（部分相对时间用例的 `as_of`
取数据末日而非末日 +1，原因是"今天"必须是有数据的那一天）。
`as_of` 的写法当前存在两种格式（`YYYY-MM-DD` 与 `YYYYMMDD`），
本契约只要求"逐条显式声明"，不要求跨用例格式统一——格式统一属另一变更。

**契约约束结构与必备字段，不约束条数与具体场景清单。**
用例集会随覆盖缺口扩充（本文件曾把具体条数写进 Purpose 与正文，随即在
18 → 29 → 37 两次扩容后过期），把条数写进契约会让它每轮扩容后立即过期。
**当前条数与分布以 `eval/cases_chain.yaml` 为唯一来源，本契约不复制它。**

#### Scenario: 用例集完整
- **WHEN** 读取 eval/cases_chain.yaml
- **THEN** 每条用例含 id / category / judge / question / as_of，且 id 全局唯一
- **AND** 非 refused 类用例的 gold_sql 能通过 EXPLAIN 校验

#### Scenario: 用例扩充不需要改契约
- **WHEN** 新增用例导致条数变化
- **THEN** 本契约无需修改；只有「必备字段变化」与「新增判定类型」两种情形才需要

#### Scenario: 条数以用例文件为准
- **WHEN** 需要知道当前用例条数或分类分布
- **THEN** 读取 `eval/cases_chain.yaml`，不在本契约的正文或 Purpose 里查
- **AND** 2026-12-24 实测该文件为 42 条（查询链路 37 + 权限辖域 5），
  其中 1 条 `known_fail`（C13），门禁分母为 41——**此数字仅作核对锚点，不作契约条文**
