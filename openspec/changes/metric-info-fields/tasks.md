# 任务：metric_info 字段扩展（B3）

> 执行者：WorkBuddy　评审：lead
> 依据：`design.md`。**总则：只改本文件声明的文件；`app/agent/nodes/**` 一行都不许动。**

---

## 禁止清单

1. ❌ 改 `app/agent/nodes/**`（尤其 `filter_metric`）
2. ❌ 改 `openspec/changes/archive/**`
3. ❌ 新建 `metric_version` 表（D1 已否）
4. ❌ 用 `DROP TABLE` 重建 `metric_info`
5. ❌ 改既有列的类型或可空性
6. ❌ 顺手"优化" mapper 里其它字段

---

## T1 · 基线变更（2 处）

**改哪里**
- `openspec/project.md` 约束 C2 段
- `openspec/specs/metric-governance.md` §2 字段表

**怎么改**
1. C2 原文「元数据固定 4 张表」后追加：
   > 「表名与表数不变；**允许加列**，加列须走变更。当前 `metric_info` 含 7 个扩展列（B3）。」
2. `metric-governance` §2 字段表补一行：
   | `disabled_reason` | `enabled=false` 时必填，写明缺什么数据 |

**别动**：C2 的其它表述；§2 已有字段行
**验收**
```powershell
Select-String -Path openspec\project.md -Pattern '允许加列'          # ≥1
Select-String -Path openspec\specs\metric-governance.md -Pattern 'disabled_reason'  # ≥2
```
**证据**：命令 + 输出

---

## T2 · 迁移脚本（新建并执行）

**改哪里**：新建 `data-lx-agent/app/scripts/migrate_metric_info_fields.py`
**怎么改**：按 `design.md` §4 实现（查 `information_schema` → 补列 → 回填 `enabled/version` → 打印摘要）
**别动**：`init_dw_tables.py`、`build_meta_knowledge.py`
**验收**
```powershell
cd data-lx-agent
uv run python -m app.scripts.migrate_metric_info_fields
# 第一次：新增 7 列；回填 0 行（NOT NULL DEFAULT 1 已在 ADD 时填好旧行，属正常，不是漏回填）
uv run python -m app.scripts.migrate_metric_info_fields
# 第二次：新增 0 列、7 列已存在、回填 0 行（幂等）
```
**证据**：两次运行原文 + 输出

---

## T3 · ORM 实体

**改哪里**：`app/repositories/mysql/meta/models/metric_info_mysql.py`
**怎么改**：加 7 个 `mapped_column`，类型见 `design.md` §1；`enabled` 用 `Integer, default=1`，`effective_from` 用 `Date`
**别动**：原有 5 列
**验收**：`uv run python -c "from app.repositories...models.metric_info_mysql import MetricInfoMySQL as M; print([c.name for c in M.__table__.columns])"` → 12 个
**证据**：命令 + 输出

---

## T4 · 业务实体

**改哪里**：`app/models/metric_info.py`
**怎么改**：`MetricInfo` 加 7 个字段，**全部带默认值**（`enabled: bool = True`、`version: int = 1`，其余 `Optional = None`；`visible_roles` 用 `List[str] = field(default_factory=list)`）
**别动**：原有字段顺序（避免位置参数调用出错）
**验收**：`MetricInfo(id="X")` 可构造，且 `enabled is True`
**证据**：命令 + 输出

---

## T5 · 映射器（最容易出错的一张卡）

**改哪里**：`app/repositories/mysql/meta/mappers/metric_info_mapper.py`
**怎么改**：
- `to_model`：`enabled = True if orm.enabled is None else bool(orm.enabled)`；**不得写 `orm.enabled or 1`**（会把 0 变成 1）
- `to_model`：`version = 1 if orm.version is None else orm.version`
- `to_orm`：透传 7 个字段；`enabled` 存 1/0 整数
- `visible_roles`：ORM 存 CSV 字符串 ↔ 实体 `List[str]` 互转（空串 → `[]`）
**别动**：`relevant_columns` / `alias` 的 JSON 兜底逻辑
**验收**（0 值必须读回 0）
```powershell
# 断言 enabled=0 的行读回仍是 0
docker exec -i data-lx-mysql mysql -uroot -p123456 -e "UPDATE meta.metric_info SET enabled=0 WHERE id=(SELECT id FROM (SELECT id FROM meta.metric_info LIMIT 1) t);"
uv run python -c "
import asyncio
from app.repositories.mysql.meta.mappers.metric_info_mapper import to_model
from app.repositories.mysql.meta.models.metric_info_mysql import MetricInfoMySQL
m = to_model(MetricInfoMySQL(id='X', name='n', enabled=0, version=None))
print('enabled=', m.enabled, 'version=', m.version)"   # enabled= False  version= 1
```
**证据**：两条命令 + 输出；改完记得把 `enabled` 改回 1

---

## T6 · 配置结构

**改哪里**：`app/conf/meta_config.py`
**怎么改**：`MetricConfig` 加 7 个可选字段 + 默认值（`enabled: bool = True`、`version: int = 1`、`visible_roles: list[str] = field(default_factory=list)`）
**别动**：`ColumnConfig` / `TableConfig`
**验收**：用**旧** `conf/meta_config.yaml` 加载，不报错（新字段走默认）
**证据**：加载命令 + 输出

---

## T7 · 构建时过滤停用指标

**改哪里**：`app/services/meta_knowledge_service.py` 的 `_save_metric_info_to_qdrant`
**怎么改**：向量化前过滤 `enabled=False` 的指标；MySQL 写入**不过滤**（治理需要留档）
**别动**：`_save_metric_info_to_meta_db` 的写入顺序；幂等逻辑
**验收**
```powershell
# 把 1 个指标置 enabled=false 后重建，Qdrant 点数应比之前少 1
# 记录重建前后 points_count（用 qdrant HTTP /collections/<name>）
```
**证据**：重建前后点数截图/输出 + 差值

---

## T8 · 写入新字段

**改哪里**：`app/services/meta_knowledge_service.py` 的 `_save_metric_info_to_meta_db`（构造 `MetricInfo` 处）
**怎么改**：把 `MetricConfig` 的 7 个新字段透传给 `MetricInfo`
**别动**：指标 id 生成规则（`uuid5` 或 `name`，保持现状）
**验收**：现有配置重建后，`SELECT formula,unit,enabled,version FROM metric_info LIMIT 1` 有值（旧配置公式为空属正常，`enabled=1` 必须有）
**证据**：SQL + 输出

---

## T9 · 验收汇总

```powershell
cd E:\学习\智数
# ① 列数 12
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='meta' AND table_name='metric_info';"
# ② 旧数据完好
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "SELECT COUNT(*),SUM(enabled=1),SUM(version=1) FROM meta.metric_info;"
# ③ 幂等
uv run --directory data-lx-agent python -m app.scripts.migrate_metric_info_fields
# ④ 范围受控（不得出现 nodes/）
git diff --stat
git status --short
```

**证据**：四条命令 + 原始输出。

---

## 完成定义（DoD）

| # | 条件 |
|---|---|
| 1 | T1–T8 完成，各自验收命令通过 |
| 2 | `metric_info` 12 列，旧 6 行 `enabled=1/version=1` |
| 3 | `enabled=0` 读回仍为 0（T5 的 0 值用例） |
| 4 | 迁移脚本跑两次，第二次"回填 0 行" |
| 5 | `app/agent/nodes/**` 零改动 |
| 6 | `git diff --stat` 只含 proposal 声明范围 |
| 7 | 旧配置仍能重建知识库（不报错） |
