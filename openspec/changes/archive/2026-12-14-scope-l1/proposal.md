# Proposal

## Why

`org-scope-auth` 有两条 `[L1]` 条款至今未实现：列级投影裁剪与指标级可见性。
行级辖域管"能看哪些行"，这两条管"能看哪些列与指标"——维度不同，缺一不可。

调研发现两处契约与现实的偏差，必须先在本次修掉：

一、角色词表不一致。基线定义 `hq / region / area / supervisor / store / franchisee`，
`metric_info.visible_roles` 也按这套填值；但 M1b-1 的 `eval/principals.yaml`
用了 `admin / region_manager / store_manager`，四个 persona 只有一个对得上。
不改词表，指标级过滤会全部失效，而且是静默失效——所有人都被拒，
看起来像"指标召回坏了"。

二、敏感列清单超出实际 schema。基线列了 5 个，dw 里只存在 2 个
（`dim_product.cost_price`、`dws_store_day.cost`）。按原清单实现，
有三个列永远裁不到，等于契约在说谎。

## What Changes

### 1. 角色词表统一（前置修复）

`eval/principals.yaml` 的 role 改为基线六角色词表：
`hq_admin`→`hq`、`region_east`→`region`、`store_cs01`→`store`、`franchisee`→`franchisee`。
`mint_token.py` 示例与 `tests/test_auth.py` 的断言同步。

### 2. 指标级可见性

- `filter_metric` 按 `identity.role` 与 `metric_info.visible_roles` 求交集
- 部分不可见 → 剔除，并把被剔指标名记入 state（供澄清话术）
- 全部不可见 → 返回澄清（新原因 `clarify`），拒绝生成 SQL
- **不得静默替换成别的指标**

### 3. 列级投影裁剪

- 结果集中出现敏感列且当前角色不可见 → 裁掉该列
- 先推 `{"scope_notice": {...}}` 帧，再推 `{"result": ...}`
- **不可用 NULL 代替裁剪**
- 敏感列清单以实际 schema 为准：`cost`、`cost_price`（改基线为 2 个）

### 4. SSE `[L1]` 字段登记

在 `sse-protocol` 的扩展字段登记表登记 `scope_notice`：
类型 object；含义「被裁剪的列与原因」；消费者「前端提示条」；
前端降级「忽略该帧，不显示提示，不中断渲染」。

## What Does Not Change

- 不改行级辖域注入（M1b-1 已完成）
- 不做会话归属（M1b-3）
- 不改 SSE `[L0]` 四字段
- 不新增 SSE 字段以外的帧类型

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | principals 四个 persona 的 role 全在六角色词表内 | 4/4 |
| 2 | franchisee 问毛利率 | 澄清话术，非静默替换 |
| 3 | hq 问同一问题 | 正常返回 |
| 4 | franchisee 查询含 `cost_price` 的结果 | 该列被裁，且先收到 `scope_notice` 帧 |
| 5 | hq 查询同一结果 | 列完整，无 `scope_notice` 帧 |
| 6 | 现有 16 条评测 | 16/16，数值逐条不变 |
| 7 | `sse-protocol` 登记表含 `scope_notice` | 1 行，六列齐全 |
| 8 | 探针六条 + 自检 | 全 PASS |

## Risks

| 风险 | 对冲 |
|---|---|
| 改角色词表影响 M1b-1 行级测试 | 行级只看 `org_paths`，不看 role；改完重跑 16 条验证 |
| 裁剪误伤正常结果 | 只裁敏感列，且仅对无权限角色；hq 视角列完整 |
| 澄清话术与既有 REFUSE 混淆 | 新增独立 `clarify` 原因，与 `blocked_reason` 分开 |
| `scope_notice` 帧破坏前端解析 | 前端本就要求忽略未知字段；登记表写明降级方式 |
