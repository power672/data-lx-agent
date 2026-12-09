# 任务：链式模型知识库重建（M0-5）

> 执行者：WorkBuddy　评审：lead
> **前置：B3 必须已完成并验收**（否则 `formula/unit/enabled` 等列不存在，写入会被静默丢弃）。
> 依据：`design.md`。**总则：只新增配置文件 + 重建知识库，不改节点、不改表结构。**

---

## 禁止清单

1. ❌ 改 `app/agent/nodes/**`
2. ❌ 改 `conf/meta_config.yaml`（旧配置保留对照）
3. ❌ 改 `dw` 表结构
4. ❌ 自创指标或改口径措辞（口径由设计定）
5. ❌ 把 4 个停用指标设为 `enabled: true`（数据没到）
6. ❌ 改 `archive/**`

---

## T1 · 表段（10 张）

**改哪里**：新建 `data-lx-agent/conf/meta_config_chain.yaml`
**怎么改**：按 `design.md` §1 写 `tables:`，每表 `name / role / description / columns[]`；
每列 `name / role(PK|FK|M|D) / description / alias / sync`
**别动**：旧的 `meta_config.yaml`
**验收**
```powershell
cd data-lx-agent
python -c "import yaml;d=yaml.safe_load(open('conf/meta_config_chain.yaml',encoding='utf-8'));print(len(d['tables']), sum(len(t['columns']) for t in d['tables']))"
# 期望：10  >60
```
**证据**：命令 + 输出；随机 2 张表的原文

---

## T2 · 指标段（24 条，20 启用）

**改哪里**：同一文件
**怎么改**：按 `design.md` §3 写 `metrics:`，每条 9 个字段：
`name / alias / formula / unit / grain / relevant_columns / visible_roles / version / enabled`
4 个停用项补 `disabled_reason`
**别动**：不要改 `design.md` 里的公式措辞
**验收**
```powershell
python -c "import yaml;d=yaml.safe_load(open('conf/meta_config_chain.yaml',encoding='utf-8'));m=d['metrics'];print(len(m), sum(1 for x in m if x.get('enabled',True)), sum(1 for x in m if x.get('enabled') is False))"
# 期望：24 20 4
```
**证据**：命令 + 输出；4 条停用项的 `name + disabled_reason`

---

## T3 · 关联段（column_metric）

**改哪里**：同一文件
**怎么改**：为 20 个启用指标写 `relevant_columns`，**每个字段必须在 T1 的字段清单里存在**
**别动**：不涉及的字段不要加
**验收**：写一个校验脚本（可临时），断言所有 `relevant_columns` 都能在 `tables` 里找到；输出"缺字段 0"
**证据**：脚本 + 输出 + 检查的字段总数

---

## T4 · 重建并校验

**怎么改**：不改代码，只执行
```powershell
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml
```
**验收**
```powershell
# ① meta 四表
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "
SELECT 'table_info',COUNT(*) FROM meta.table_info UNION ALL
SELECT 'column_info',COUNT(*) FROM meta.column_info UNION ALL
SELECT 'metric_info',COUNT(*) FROM meta.metric_info UNION ALL
SELECT 'metric_enabled',COUNT(*) FROM meta.metric_info WHERE enabled=1 UNION ALL
SELECT 'column_metric',COUNT(*) FROM meta.column_metric;"
# 期望：10 / >60 / 24 / 20 / 20

# ② Qdrant 两个 collection 点数 > 0
# ③ ES _count > 0
```
**证据**：重建日志尾部 + ① 输出 + ②③ 的返回值

---

## T5 · 幂等复验

**怎么改**：再跑一次 T4 的重建
**验收**：① 的五个数字**完全不变**
**证据**：两次 ① 的输出并列对比

---

## T6 · 冒烟 3 问

**怎么改**：不改代码，跑 3 个问句，记录生成的 SQL 与结果
| # | 问句 |
|---|---|
| 1 | 华东大区上周销售额多少 |
| 2 | 长沙门店上个月销售额排名 |
| 3 | 膨化品类本月占比多少 |

**验收**：每条给出「问句 → 生成的 SQL → 结果 → 手写 SQL 结果 → 偏差」
**判定**：SQL 可执行 + 偏差 ≤ 0.01 + 未出现"表不存在"
**证据**：3 组四列对照表

---

## 完成定义（DoD）

| # | 条件 |
|---|---|
| 1 | 10 表 / >60 字段 / 24 指标（20 启用、4 停用带原因） |
| 2 | meta 四表计数与期望一致 |
| 3 | Qdrant / ES 均有数据 |
| 4 | 重建两次计数不变 |
| 5 | 冒烟 3 问全部通过 |
| 6 | `app/**` 除新配置文件外零改动 |
| 7 | 旧 `meta_config.yaml` 未被修改 |
