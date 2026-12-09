# 设计：metric_info 字段扩展（B3）

> 依据 `proposal.md` 的 D1–D3。WorkBuddy 按 `tasks.md` 执行，不得扩大范围。

---

## 1. 表结构

```sql
ALTER TABLE metric_info
  ADD COLUMN formula          varchar(500) NULL COMMENT '口径公式（可执行 SQL 片段）',
  ADD COLUMN unit             varchar(20)  NULL COMMENT '单位：元/单/人/件/%/天',
  ADD COLUMN enabled          tinyint      NOT NULL DEFAULT 1 COMMENT '1 启用 / 0 停用',
  ADD COLUMN version          int          NOT NULL DEFAULT 1 COMMENT '口径版本，改口径 +1',
  ADD COLUMN effective_from   date         NULL COMMENT '生效日期',
  ADD COLUMN visible_roles    varchar(200) NULL COMMENT '可见角色，逗号分隔；NULL=全部可见',
  ADD COLUMN disabled_reason  varchar(200) NULL COMMENT '停用原因（缺什么数据）';
```

**列语义**：

| 列 | 取值约束 | 谁来写 |
|---|---|---|
| `formula` | 可执行 SQL 片段，引用 `relevant_columns` 里的字段 | M0-5 的 YAML |
| `unit` | 枚举字符串 | 同上 |
| `enabled` | 1/0；**0 时不进 Qdrant** | 同上 |
| `version` | ≥1，改口径必 +1 | 同上 |
| `effective_from` | 日期；NULL 表示自建库起生效 | 同上 |
| `visible_roles` | `hq,region,area,supervisor,store,franchisee` 的子集 | M1 起使用 |
| `disabled_reason` | `enabled=0` 时必填 | 同上 |

**为什么全是可空/带默认**：表里已有 6 行旧数据，`NOT NULL` 无默认值会让 `ALTER` 直接失败。

---

## 2. 数据流转（关键：`enabled` 在哪一步生效）

```
meta_config.yaml (MetricConfig)
   │  build_meta_knowledge
   ├─→ MySQL metric_info        写入全部（enabled=0 也写，便于治理与审计）
   └─→ Qdrant metric collection 只写 enabled=1 的
              │  recall_metric
              └─→ state.metric_infos ──→ filter_metric（LLM 过滤）
```

**决策 D3 的落地**：停用指标**在构建期就不向量化**。
好处：模型永远看不到它，不可能编造；运行时零判断。
代价：问"缺货率"时召回为空，模型可能转而答别的——由提示词的"无匹配指标不得臆造"兜底（M0-5 一并处理）。

> **不要**在 `filter_metric` 里加 `enabled` 判断：`metric_infos` 来自 Qdrant payload，若停用项根本不入库，运行时判断是死代码。

---

## 3. 四个数据结构必须同步（漏一个就出错）

| 文件 | 现状 | 改后 | 漏改的症状 |
|---|---|---|---|
| `app/models/metric_info.py` | dataclass 5 字段 | +7，**全部带默认值** | 构造报 `TypeError` |
| `app/repositories/mysql/meta/models/metric_info_mysql.py` | ORM 5 列 | +7 列 | 写库丢字段 |
| `app/repositories/mysql/meta/mappers/metric_info_mapper.py` | 双向 | `to_model` 兜底 `enabled` None→1；`to_orm` 透传 | 读出 `enabled=None`，被当假值 |
| `app/conf/meta_config.py` | `MetricConfig` 4 字段 | +7，可选、带默认 | YAML 里有值也读不到 |

**`MetricInfoQdrant` 本次不加字段**：停用项不向量化，`enabled` 在 payload 里没有消费方；`visible_roles` 等 M1 需要时再加（届时属 L1 扩展，需在 metric-governance 登记）。

---

## 4. 迁移脚本

新增 `app/scripts/migrate_metric_info_fields.py`：

```
读 information_schema.columns（库 meta，表 metric_info）
  → 计算缺失列集合
  → 逐条 ALTER TABLE ADD COLUMN
  → 旧行回填：UPDATE ... SET enabled=1, version=1 WHERE enabled IS NULL OR version IS NULL
  → 打印：新增了哪几列 / 已存在哪几列 / 回填行数
```

**幂等要求**：第二次运行输出"7 列已存在，回填 0 行"，且不报错。

> **为什么回填常见是 0 行**：`enabled/version` 带 `NOT NULL DEFAULT 1`，`ADD COLUMN` 时 MySQL 已把旧行填成 1，
> 后续 `UPDATE ... WHERE IS NULL` 自然命中 0 行。**回填语句只作兜底，不作为验收指标**；
> 验收看的是「旧 6 行 `enabled=1 / version=1`」这个结果，而不是回填计数。
**禁止**：用 `DROP TABLE` 重建（会丢旧 6 行指标）。

---

## 5. 兼容性

| 场景 | 处理 |
|---|---|
| 旧数据无新列值 | `to_model` 兜底：`enabled = True if orm.enabled is None else bool(orm.enabled)`（**不得写 `or 1`**）；`version = 1 if orm.version is None else orm.version`；其余 `None` |
| 旧 `meta_config.yaml`（无新字段） | `MetricConfig` 默认值补齐，构建不报错 |
| 回滚 | `ALTER TABLE ... DROP COLUMN` 7 列；因未改任何既有列，回滚无数据损失 |

---

## 6. 验收（命令级）

```powershell
cd data-lx-agent

# ① 列与默认值（期望 12 列，7 个新列）
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "
SELECT column_name, column_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema='meta' AND table_name='metric_info' ORDER BY ordinal_position;"

# ② 旧数据结果（期望 6 行，全部 enabled=1 / version=1；这不是回填计数）
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "
SELECT COUNT(*) total, SUM(enabled=1) en, SUM(version=1) ver FROM meta.metric_info;"

# ③ 幂等（再跑一次，应输出"已存在"且 0 回填）
uv run python -m app.scripts.migrate_metric_info_fields

# ④ 读路径不被破坏（旧配置重建知识库，不报错）
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml

# ⑤ 范围受控
git diff --stat
```

---

## 7. 风险

| 风险 | 对冲 |
|---|---|
| `ALTER` 加到一半失败 | 逐列执行并打印进度；重跑幂等 |
| mapper 兜底写成 `enabled or 1`，把 0 当 1 | **必须写 `True if orm.enabled is None else bool(orm.enabled)`**；验收里要有 `enabled=0` 的读回用例 |
| 停用指标仍被向量化 | 验收：把 1 个指标置 0 后重建，Qdrant 点数应 +N−1 |
| 有人顺手改 `filter_metric` | tasks 明确"节点零改动"，`git diff` 校验 |
