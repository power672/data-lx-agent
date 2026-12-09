# 基线契约 · 指标治理（metric-governance）

> 版本 v2 · 新增基线。落地 `project.md` 约束 P2（口径唯一）。
> **status: 部分实现** —— 口径已在 `conf/meta_config*.yaml` 定义，版本/启用字段待 M0-5 落地。

---

## 1. 唯一来源 [L0]

指标定义**只能**来自 `meta` 库 `metric_info` 表，且 `enabled = true`。

| 禁止 | 原因 |
|---|---|
| 在提示词里写口径（如"客单价=销售额/订单数"） | 改口径要改 prompt，必然漂移 |
| 在代码里硬编码公式 | 同上，且无法审计 |
| 由模型自行推断口径 | 同名不同义，两个区域算出两个数 |
| 前端计算衍生指标 | 口径逃出治理范围 |

**推论**：`generate_sql` 的上下文只允许出现"已启用指标的名称与口径描述"，不得出现未启用指标。

---

## 2. 指标条目结构（M0-5 后生效） [L1]

```yaml
- name: AOV
  alias: [客单价, 平均客单]
  formula: "SUM(order_amount) / COUNT(DISTINCT order_id)"
  unit: 元
  grain: [day, week, month, year]
  relevant_columns: [fact_order.order_amount, fact_order.order_id]
  visible_roles: [hq, region, area, supervisor, store]   # 不含 franchisee
  version: 1
  effective_from: 2026-12-01
  enabled: true
```

| 字段 | 约束 |
|---|---|
| `formula` | 必须是可执行 SQL 片段，且能被 gold SQL 验证 |
| `grain` | 至少包含 `day`；周/月/年由 `dim_date` 的键派生，不得另算 |
| `visible_roles` | 与 `org-scope-auth.md` 的角色枚举一致 |
| `enabled` | `false` 时**不进召回语料**，模型不得答该指标 |
| `version` | 口径变更时 +1，旧版本保留（可追溯） |
| `disabled_reason` | `enabled=false` 时必填，写明缺什么数据 |

---

## 3. 24 个指标的范围 [L1]

清单与状态以 `openspec/roadmap/08-设计-M0-5-指标口径与知识库重建.md` §4.2 为准。

| 分组 | 数量 | 说明 |
|---|---|---|
| 结果层 | 5 | GMV / 订单量 / AOV / 来客数 / 连带率 |
| 过程层 | 7 | 单店日均 / 坪效 / 折扣率 + 4 个待数据 |
| 结构层 | 5 | 品类占比 / 自有品牌 / 会员渗透 / 渠道占比 / TopSKU |
| 健康层 | 7 | SSSG / WoW / YoY / YTD / 达成率 / 排名 / 闭店率 |
| **启用** | **20** | 立即可算 |
| **停用** | **4** | 动销率、缺货率、库存周转、人效（依赖库存快照/排班） |

**停用指标的硬要求**：`enabled: false` + `disabled_reason`（写明缺什么数据）。
不得用"暂无数据"含糊处理——那会让模型编一个数出来。

---

## 4. 口径变更流程 [L0]

```
提案（为什么改、影响哪些指标、前后差异）
 → 影响评估（哪些 gold 值会变、哪些历史会话的解释失效）
 → 评审通过
 → 改 YAML（version +1、effective_from 更新）
 → 重建知识库
 → 跑评测（27 条口径用例必须全过）
 → 归档
```

**禁止**：直接改 YAML 不升 version；改完不重建知识库；改完不跑评测。

---

## 5. 口径正确性的证明方式 [L0]

每个启用的指标必须满足：

1. 有 **gold SQL**（手写，非模型生成）
2. 有 **1 条以上评测用例**，断言值相等（容差 0.01）
3. 有 **边界说明**：除零、空结果、闭店门店、跨月周

> 没有 gold SQL 的指标，视为"未验证"，不得在简历/汇报中声称"已实现"。

---

## 6. 验收标准

- [ ] `metric_info` 中启用的指标数 = 20，停用 = 4，且停用项有 `disabled_reason`
- [ ] 每个启用指标有 gold SQL 与至少 1 条评测用例
- [ ] 提示词中不含任何口径公式（grep 检查）
- [ ] 代码中不含指标公式（grep 检查 `SUM(` 出现在非 SQL 上下文的硬编码）
- [ ] 改口径后评测全过且 version 递增

---

## 7. 已知边界

| 项 | 说明 |
|---|---|
| 集团/加盟结算口径 | 不在本期范围（涉及财务口径，需业务方确认） |
| 同比的"可比日" | 由 `time-semantics`（M2）定义，本基线只要求"不得用整月硬比" |
| 排名口径 | 同指标内排名，不跨指标混合排名 |
