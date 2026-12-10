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
  formula: "SUM(fact_order.order_amount) / COUNT(DISTINCT fact_order.order_id)"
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
| `formula` | 口径说明，使用全限定列名（表.列），不要求可直接执行；详见 §8.6 |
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

---

## 8. 增量契约（B3 / M0-5 · 2026-12）

### 8.1 metric_info 结构

`meta.metric_info` 必须为 12 列：原 5 列（id / name / description / relevant_columns / alias）
+ formula / unit / enabled / version / effective_from / visible_roles / disabled_reason。
既有 5 列的类型与可空性不得改动。

#### Scenario: 旧数据可读
- Given 表内已有仅含原 5 列的指标行
- When 执行迁移脚本
- Then 旧行 enabled=1、version=1，读取不报错

### 8.2 停用指标的存储与召回

enabled=false 的指标必须写入 MySQL（治理留档），但不得进入向量索引。

#### Scenario: 重建时排除
- Given 1 个指标 enabled=false
- When 重建指标向量
- Then Qdrant 点数比全启用时少 1，且该指标仍在 MySQL 中

### 8.3 配置层日期类型

配置 YAML 的 effective_from 为 ISO 字符串（YYYY-MM-DD）；实体层为 datetime.date。
转换必须在构造实体时显式完成，格式错误抛 ValueError，不得依赖数据库隐式转换。

#### Scenario: 坏值必须报错
- Given effective_from='2026/12/01'
- When 构造实体
- Then 抛 ValueError，且不写入数据库

### 8.4 链式模型元数据范围

元数据必须覆盖 10 张表、24 个指标；其中 20 个 enabled=true，
4 个 enabled=false 且带 disabled_reason（动销率 / 缺货率 / 库存周转天数 / 人效）。

#### Scenario: 停用项可解释
- Given 4 个指标依赖尚未造数的数据源
- When 导入元数据
- Then 它们 enabled=false 且 disabled_reason 写明缺什么数据

### 8.5 重建幂等

连续两次重建，meta 四表计数与 Qdrant 点数必须完全不变。

#### Scenario: 二次重建
- Given 已成功重建一次
- When 再执行一次相同重建
- Then table_info=10、metric_info=24、Qdrant 点数不变

### 8.6 指标口径（formula）

指标的 `formula` 必须是口径说明 + 全限定列名（`表.列`），不得使用短别名（如 `f.` / `l.` / `d.`）；
JOIN 由生成阶段补齐，不写进 formula。

#### Scenario: 短别名不被接受
- Given 某指标的 formula 写成 `SUM(f.order_amount)`
- When 校验元数据配置
- Then 视为不合格，必须改写为 `SUM(fact_order.order_amount)`

### 8.7 表级 role 词汇

表的 `role` 只能是 `dim` / `fact` / `agg` 三者之一，不得新增其它值。

#### Scenario: 汇总层用 agg
- Given `dws_store_day`、`ads_store_month` 属预聚合层
- When 写入元数据
- Then 其 `role` 为 `agg`，与维度表 `dim`、明细事实表 `fact` 区分
