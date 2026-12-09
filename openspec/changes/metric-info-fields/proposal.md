# 提案：metric_info 字段扩展（B3）

> 状态：待评审　上游：`openspec/roadmap/10-状态与下一步.md` §5
> 本变更**修改基线**（`project.md` 约束 C2）并**动代码**，范围大于 B0。

---

## 1. 为什么现在做

M0-5 要把 24 个指标写进知识库，但当前 `metric_info` 只有 5 个字段：
`id / name / description / relevant_columns / alias` —— **没有公式、没有单位、没有启用开关**。

直接后果（三条，都不是"以后再说"能绕过的）：

| # | 问题 | 后果 |
|---|---|---|
| 1 | 口径无处存 | 只能写进 `description` 散文里，无法校验、无法结构化召回 |
| 2 | 停用指标无法排除 | 4 个依赖库存的指标（动销/缺货/周转/人效）会被召回，模型只能编 |
| 3 | 角色可见性无处存 | M1 的指标级权限只能写死在代码里 |

这是 **L5（口径唯一）** 能否成立的前提：`enabled` 必须能被 SQL 过滤，否则 `filter_metric` 无从排除。

---

## 2. 范围

### 2.1 基线变更（必须先改）

| 文件 | 改什么 |
|---|---|
| `openspec/project.md` 约束 C2 | 「元数据 4 张表固定」→ 补一句「表名与表数不变；**允许加列**，加列须走变更」 |
| `openspec/specs/metric-governance.md` §2 | 字段表补 `disabled_reason` 一行 |

### 2.2 表结构

`meta.metric_info` 增加 7 列：`formula / unit / enabled / version / effective_from / visible_roles / disabled_reason`。

### 2.3 代码（四处必须同步）

| 文件 | 角色 |
|---|---|
| `app/repositories/mysql/meta/models/metric_info_mysql.py` | ORM 实体 |
| `app/models/metric_info.py` | 业务实体（dataclass） |
| `app/repositories/mysql/meta/mappers/metric_info_mapper.py` | 双向映射 |
| `app/conf/meta_config.py` | `MetricConfig` 配置结构 |
| `app/scripts/`（新增迁移脚本） | 幂等加列 |

> 只改其中一处是**必然出错**的：ORM 加了、mapper 没加 → 读出来是空；配置加了、写入没加 → 存不进去。

### 2.4 明确不做

- ❌ 不新建表（不搞 `metric_version` 表）
- ❌ 不改任何 Agent 节点逻辑（`filter_metric` 不动，靠"停用指标不进召回"实现）
- ❌ 不改 `/api/query` 契约
- ❌ 不填 24 个指标的实际值（那是 M0-5）

---

## 3. 影响面

| 维度 | 影响 |
|---|---|
| 兼容性 | 新列全部**可空或带默认值**，旧 6 行数据无需改写即可读 |
| 破坏性 | 无（读取路径不依赖新列） |
| 回滚 | 加列可回滚（`DROP COLUMN` 7 列）；**不改任何已有列**，回滚无数据损失 |
| 对 M0-5 | 解锁：24 指标可写、可按 `enabled` 过滤 |

---

## 4. 决策记录

| # | 决策 | 结论 | 理由 |
|---|---|---|---|
| D1 | 加列 vs 新建版本表 | **加列** | 口径是指标属性，不是独立实体；避免 5 张表破 C2 更狠 |
| D2 | 是否连带 `visible_roles` | **一并加**（Owner 已确认） | 同一个表只动一次；M1 直接用 |
| D3 | `enabled=false` 如何生效 | **构建时跳过**，不在运行时过滤 | 不进召回语料即"模型见不到"，比运行时再判更彻底；且少一处判断 |

---

## 5. 验收标准（详见 tasks）

| # | 检查 | 期望 |
|---|---|---|
| 1 | 表列数 | 12（原 5 + 新 7） |
| 2 | 旧数据 | 6 行仍可读，`enabled=1`、`version=1` |
| 3 | 建成后重建知识库 | 不报错 |
| 4 | `git diff` 范围 | 仅 proposal 声明的文件 |
| 5 | 回滚演练 | 删 7 列后系统仍可启动 |

---

## 6. 风险

| 风险 | 对冲 |
|---|---|
| 加列时表已有数据，`NOT NULL` 无默认值会失败 | `enabled` 用 `DEFAULT 1`，其余可空 |
| 迁移脚本非幂等，跑两次报错 | 先查 `information_schema.columns` 再加 |
| 有人只改 ORM 不改 mapper | tasks 里四文件绑定为同一张卡，验收要求"读回非空" |
