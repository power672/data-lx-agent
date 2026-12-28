# 基线契约 · 指标治理（metric-governance）

> 版本 v2 · 新增基线。落地 `project.md` 约束 P2（口径唯一）。
> 口径已在 `conf/meta_config*.yaml` 定义；实现状态见 `openspec/roadmap/11-进度总览.md`。

## Purpose
指标治理 SHALL 让每个指标的口径只有一个来源、一个版本、一套证明方式，
使同名指标在任何区域、任何时间都算出同一个数。

## Requirements

---

### Requirement: 唯一来源 [L0]
指标定义 SHALL 只来自 `meta` 库 `metric_info` 表，且仅 `enabled = true` 可被使用。

指标定义**只能**来自 `meta` 库 `metric_info` 表，且 `enabled = true`。

| 禁止 | 原因 |
|---|---|
| 在提示词里写口径（如"客单价=销售额/订单数"） | 改口径要改 prompt，必然漂移 |
| 在代码里硬编码公式 | 同上，且无法审计 |
| 由模型自行推断口径 | 同名不同义，两个区域算出两个数 |
| 前端计算衍生指标 | 口径逃出治理范围 |

**推论**：`generate_sql` 的上下文只允许出现"已启用指标的名称与口径描述"，不得出现未启用指标。

#### Scenario: 改口径只改一处
- **WHEN** 需要调整某个指标的口径
- **THEN** 只改 `metric_info`，不改提示词或代码里的公式

#### Scenario: 停用指标不入上下文
- **WHEN** 指标 `enabled = false`
- **THEN** 不出现于 `generate_sql` 的上下文，模型不得答该指标

---

### Requirement: 指标条目结构（M0-5 后生效） [L1]
指标条目 SHALL 按下列字段与约束定义，口径变更时 `version` 递增且旧版本保留。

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

#### Scenario: 口径变更升版本
- **WHEN** 某指标的 `formula` 被修改
- **THEN** `version` 加 1，旧版本记录保留可追溯

---

### Requirement: 24 个指标的范围 [L1]

指标范围 SHALL 为 24 个（分层：结果层 / 过程层 / 结构层 / 健康层）。

**每个指标 SHALL 声明 `enabled`；`enabled=false` 的必须同时声明 `disabled_reason`
（写明缺什么数据），且不得进入向量索引。**

**契约不规定启用/停用的数量配比**——停用是数据的函数，不是设计常量。
本文件此前把启用/停用写成一对固定数字，实际已变为 17 / 7（2026-12-16 停用了
`yoy` / `sssg` / `closure_rate`）。

分组结构（分组数量是设计常量，不随启停变化）：

| 分组 | 数量 | 说明 |
|---|---|---|
| 结果层 | 5 | GMV / 订单量 / AOV / 来客数 / 连带率 |
| 过程层 | 7 | 单店日均 / 坪效 / 折扣率 + 4 个待数据 |
| 结构层 | 5 | 品类占比 / 自有品牌 / 会员渗透 / 渠道占比 / TopSKU |
| 健康层 | 7 | SSSG / WoW / YoY / YTD / 达成率 / 排名 / 闭店率 |
| **合计** | **24** | 启用与停用的分配由数据决定，不在契约中固定 |

#### Scenario: 数量与状态核对
- **WHEN** 核对指标范围
- **THEN** 指标总数为 24，且每个 `enabled=false` 的指标都有非空 `disabled_reason`
- **AND** 不校验启用/停用的具体条数——那是数据的函数，会随数据源补齐而变化

#### Scenario: 停用数量不写进契约
- **WHEN** 因数据源变化停用或恢复某指标
- **THEN** 本契约无需修改，只需保证 `enabled` 与 `disabled_reason` 一致

### Requirement: 口径变更流程 [L0]

口径变更 SHALL 走完提案 → 影响评估 → 评审 → 改 YAML → 重建 → 评测 → 归档七个步骤。

```
提案（为什么改、影响哪些指标、前后差异）
 → 影响评估（哪些 gold 值会变、哪些历史会话的解释失效）
 → 评审通过
 → 改 YAML（version +1、effective_from 更新）
 → 重建知识库
 → 跑评测（全量评测必须全过）
 → 归档
```

**禁止**：直接改 YAML 不升 version；改完不重建知识库；改完不跑评测。

评测口径以 `openspec/specs/eval-contract/spec.md` 为准：**全量运行、非 known_fail
必须全过**，不写具体条数。本文件此前把口径变更的验收写成"固定条数的口径用例必须全过"，
而 37 条用例并不存在那个分组（实际分组是 `chain` 32 + `scope` 5）——把条数写进流程
会和用例扩容一起过期。

#### Scenario: 变更按流程落地
- **WHEN** 提交一次口径变更
- **THEN** 依次完成影响评估、评审、`version +1`、重建知识库、跑评测、归档，缺一步即不合规

### Requirement: 口径正确性的证明方式 [L0]
口径正确性 SHALL 由 gold SQL、评测用例与边界说明三者共同证明。

每个启用的指标必须满足：

1. 有 **gold SQL**（手写，非模型生成）
2. 有 **1 条以上评测用例**，断言值相等（容差 0.01）
3. 有 **边界说明**：除零、空结果、闭店门店、跨月周

> 没有 gold SQL 的指标，视为"未验证"，不得在简历/汇报中声称"已实现"。

#### Scenario: 无 gold 即未验证
- **WHEN** 某指标缺 gold SQL
- **THEN** 视为未验证，不得声称"已实现"

---

### Requirement: 验收标准

验收标准 SHALL 由下列 5 条构成。

- [ ] `metric_info` 的**启用数 = 配置 `meta_config_chain.yaml` 中 `enabled: true` 的条数**，停用项均有非空 `disabled_reason`；**启用/停用数与配置零偏差**——多一个或少一个都算不合格
- [ ] 每个启用指标有 gold SQL 与至少 1 条评测用例
- [ ] 提示词中不含任何口径公式（grep 检查）
- [ ] 代码中不含指标公式（grep 检查 `SUM(` 出现在非 SQL 上下文的硬编码）
- [ ] 改口径后评测全过且 version 递增

#### Scenario: 五项逐条可验

- **WHEN** 执行基线验收
- **THEN** 上列 5 条逐条可复现

#### Scenario: 启停数量不作为验收判据

- **WHEN** 验收 `metric_info` 的启用/停用数
- **THEN** **不校验写死的数字**，而是与 `conf/meta_config_chain.yaml` 中 `metrics[].enabled` 的实际条数逐项比对，**零偏差**才算通过
- **AND** 本契约不复制具体数字：数字随配置变动，写进契约必然过期。当前值见 `roadmap/11`，唯一来源是配置文件本身

### Requirement: 已知边界
已知边界 SHALL 如实列出超出本期范围的口径事项。

| 项 | 说明 |
|---|---|
| 集团/加盟结算口径 | 不在本期范围（涉及财务口径，需业务方确认） |
| 同比的"可比日" | 由 `time-semantics`（M2）定义，本基线只要求"不得用整月硬比" |
| 排名口径 | 同指标内排名，不跨指标混合排名 |

#### Scenario: 超范围口径如实说明
- **WHEN** 询问集团/加盟结算口径或跨指标排名
- **THEN** 说明不在本期范围或不属于本口径，不自行给出数

---

**增量契约（B3 / M0-5 · 2026-12）**

### Requirement: metric_info 结构
`metric_info` SHALL 为 12 列，既有 5 列的类型与可空性不得改动。

`meta.metric_info` 必须为 12 列：原 5 列（id / name / description / relevant_columns / alias）
+ formula / unit / enabled / version / effective_from / visible_roles / disabled_reason。
既有 5 列的类型与可空性不得改动。

#### Scenario: 旧数据可读
- **GIVEN** 表内已有仅含原 5 列的指标行
- **WHEN** 执行迁移脚本
- **THEN** 旧行 enabled=1、version=1，读取不报错

### Requirement: 停用指标的存储与召回
停用指标 SHALL 写入 MySQL 留档，但不得进入向量索引。

enabled=false 的指标必须写入 MySQL（治理留档），但不得进入向量索引。

#### Scenario: 重建时排除
- **GIVEN** 1 个指标 enabled=false
- **WHEN** 重建指标向量
- **THEN** Qdrant 点数比全启用时少 1，且该指标仍在 MySQL 中

### Requirement: 配置层日期类型
配置层日期 SHALL 用 ISO 字符串、实体层用 `datetime.date`，坏值显式抛 `ValueError`。

配置 YAML 的 effective_from 为 ISO 字符串（YYYY-MM-DD）；实体层为 datetime.date。
转换必须在构造实体时显式完成，格式错误抛 ValueError，不得依赖数据库隐式转换。

#### Scenario: 坏值必须报错
- **GIVEN** effective_from='2026/12/01'
- **WHEN** 构造实体
- **THEN** 抛 ValueError，且不写入数据库

### Requirement: 链式模型元数据范围

元数据 SHALL 覆盖 `dw` 库 **14 张链式表中的 10 张**（`fact_target` /
`snapshot_inventory` / `ads_store_week` / `dws_store_cate_day` 不入元数据）
与 24 个指标。

**表数量与指标总数是造数时的设计常量**（`meta.table_info` = 10、
`meta.metric_info` = 24），它们不随指标启停而变；**启用/停用数量不在本契约中规定**。

#### Scenario: 停用项可解释
- **GIVEN** 若干指标依赖尚未造数的数据源
- **WHEN** 导入元数据
- **THEN** 它们 enabled=false 且 disabled_reason 写明缺什么数据

#### Scenario: dw 表未全量入元数据
- **GIVEN** `dw` 库有 14 张链式表（`init_chain_tables.py` 建表清单）
- **WHEN** 校验 `meta_config_chain.yaml` 的 `tables:`
- **THEN** 恰好 10 张，且缺的 4 张正是 `fact_target` / `snapshot_inventory` /
  `ads_store_week` / `dws_store_cate_day`

### Requirement: 重建幂等
重建 SHALL 幂等，连续两次重建后计数与向量点数完全不变。

连续两次重建，meta 四表计数与 Qdrant 点数必须完全不变。

#### Scenario: 二次重建
- **GIVEN** 已成功重建一次
- **WHEN** 再执行一次相同重建
- **THEN** table_info=10、metric_info=24、Qdrant 点数不变

### Requirement: 指标口径（formula）
`formula` SHALL 用口径说明 + 全限定列名，不得使用短别名。

指标的 `formula` 必须是口径说明 + 全限定列名（`表.列`），不得使用短别名（如 `f.` / `l.` / `d.`）；
JOIN 由生成阶段补齐，不写进 formula。

#### Scenario: 短别名不被接受
- **GIVEN** 某指标的 formula 写成 `SUM(f.order_amount)`
- **WHEN** 校验元数据配置
- **THEN** 视为不合格，必须改写为 `SUM(fact_order.order_amount)`

### Requirement: 表级 role 词汇
表级 `role` SHALL 只能是 `dim` / `fact` / `agg` 三者之一。

表的 `role` 只能是 `dim` / `fact` / `agg` 三者之一，不得新增其它值。

#### Scenario: 汇总层用 agg
- **GIVEN** `dws_store_day`、`ads_store_month` 属预聚合层
- **WHEN** 写入元数据
- **THEN** 其 `role` 为 `agg`，与维度表 `dim`、明细事实表 `fact` 区分

### Requirement: 结构化口径进入检索 payload

`meta.metric_info.formula` SHALL 被写入 Qdrant 指标集合的 payload，键名 `formula`。

- 有非空白值时写入，值为 `formula` 原文（不做改写、不补 JOIN）。
- `formula` 为 `NULL`、空串或纯空白时，payload **MUST NOT** 含 `formula` 键
  （不得写入 `None`）：「旧 payload 无此键」与「此指标无口径」必须是同一状态。
- payload 原有的 5 个键（`id` / `name` / `description` / `relevant_columns` / `alias`）
  MUST 保持不变。

#### Scenario: 有口径的指标
- **GIVEN** 某指标 `formula` 为 `SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)`
- **WHEN** 重建知识库
- **THEN** 该指标在 Qdrant 的 payload 含 `formula` 键，值与 `metric_info` 表一致

#### Scenario: 无口径的指标
- **GIVEN** 某指标 `formula` 为 `NULL` 或空串
- **WHEN** 重建知识库
- **THEN** 该指标 payload **不含** `formula` 键，且不写入 `None`

### Requirement: 口径的向后兼容透传

`MetricInfoState.formula` SHALL 为 `NotRequired[str]`；读取 payload 时
MUST 使用 `.get()`，键缺失时不得抛 `KeyError`。

理由：`formula` 是后加的键，重建知识库之前写入的 payload 没有它，
而读路径位于每次问数的链路上——一次漏重建不得使接口不可用。

`formula` 为 `None` 或空白时，转换结果 MUST NOT 写这个键
（不写字面 `None`），与 payload 侧保持同一状态语义。

#### Scenario: 重建前的旧 payload
- **GIVEN** 某指标 payload 只有 5 个旧键、无 `formula`
- **WHEN** `convert_metric_info_from_qdrant_to_state` 处理它
- **THEN** 返回的 state 不含 `formula` 键，无异常

#### Scenario: 有口径时原样透传
- **GIVEN** payload 含 `formula` 且非空白
- **WHEN** 转换进图状态
- **THEN** state 的 `formula` 与 payload 值逐字相同

### Requirement: prompt 中的口径呈现

`generate_sql` 的指标段 SHALL 按「一条指标一组」渲染，组内含
`- <name>` / `说明：<description>` / `口径：<formula>` 三类行；
`口径：` 行 MUST 只在 `formula` 非空白时出现。

「天数分母」警告 SHALL 只在 `formula` 同时含 `COUNT(DISTINCT`（不区分大小写）
与 `date`（不区分大小写）时追加，MUST NOT 对不满足此条件的指标追加。

理由：24 个指标里只有 2 条按天数算分母。若对所有指标都挂警告，
模型会将其视为模板噪音并忽略，警告失去作用。

#### Scenario: 天数分母的指标挂警告
- **GIVEN** `sales_per_sqm` 的 formula 为 `SUM(dws_store_day.gmv)/COUNT(DISTINCT dws_store_day.date_id)/(SELECT SUM(area_sqm) FROM dw.dim_store)`
- **WHEN** 渲染指标段
- **THEN** 该指标下出现「⚠️ 分母的「天数」必须用 COUNT(DISTINCT date_id)」一行

#### Scenario: 非天数分母的指标不挂警告
- **GIVEN** `AOV` 的 formula 为 `SUM(fact_order.order_amount)/COUNT(DISTINCT fact_order.order_id)`
- **WHEN** 渲染指标段
- **THEN** 该指标只有「口径：」一行，无警告行

#### Scenario: 无口径的指标
- **GIVEN** 某指标 state 中无 `formula` 键
- **WHEN** 渲染指标段
- **THEN** 该指标只有名称与说明两行，不出现「口径：」，也不出现字面 `None`

### Requirement: 不在提示词与代码中新增口径知识

本能力 SHALL 只渲染 `metric_info` 表里的口径，MUST NOT 在 prompt 模板
或代码中写入任何公式字面量。

（对应 `metric-governance#唯一来源 [L0]`：口径只有一个来源，改口径只改一处。）

#### Scenario: 改口径只改配置
- **GIVEN** 需要调整 `AOV` 的分母
- **WHEN** 只改 `meta_config_chain.yaml` 并重建知识库
- **THEN** prompt 里出现的就是新口径，无需改 prompt 模板或代码
