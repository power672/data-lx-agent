# Tasks: 业务换皮与数据扩充（T1–T5）

> 状态标记：[x] 已完成 · [ ] 待办
> 执行纪律：每步独立验收；发现数据不一致立即停，不要带病进入下一步。

## 依赖关系

```
T1 建表 → T2 种子数据 → T3 元数据 → T4 重建知识库 → T5 回归与文案
```

## T1 · 建表重构

1. 改写 `data-lx-agent/app/scripts/init_dw_tables.py`：7 张表 DDL（按 specs/r1）
2. 建表前 `DROP TABLE IF EXISTS`（按依赖顺序：fact_order 先删）
3. 只建表，不插数据（数据交给 T2）

**验收**
- [x] `SHOW TABLES` 返回 7 张表
- [x] `DESC fact_order` 含 store_id / channel_id
- [x] 原有 5 张表字段未被破坏（dim_region 仍有 region_name/province）

## T2 · 种子数据

1. 新增 `app/scripts/seed_dw_data.py`，按 specs/r2 生成
2. 固定 seed；先清空（DELETE）再插入，保证幂等
3. 生成后跑一致性校验 SQL 并打印结果

**验收**
- [x] 行数：date 365 / region 5 / customer 500 / product 30 / store 16 / channel 4 / order 5000
- [x] 五项一致性校验全绿
- [x] 复购率在 25%~45%
- [x] 跑两次，`SELECT SUM(order_amount) FROM fact_order` 结果完全相同

## T3 · 元数据重建

1. 改写 `conf/meta_config.yaml`：7 张表的 description / 每个字段的 description+alias+role / 6 个指标
2. 字段 role 按语义标：`time`（date_id）、`identifier`（各 id）、`enum`（member_level/category/channel_name）、`measure`（order_amount/quantity）、`dimension`（其余）
3. `sync: true` 只给枚举类字段（用于 ES 取值召回）

**验收**
- [x] `column_info` ≈ 40 行、`metric_info` 6 行
- [x] 每个指标都有 formula 与 unit
- [x] 无字段遗漏（与 `DESC` 逐列比对）

## T4 · 重建知识库

```powershell
uv run --env-file .env python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
```

连跑两遍。

**验收**
- [x] MySQL meta：table_info 7 / column_info ≈40 / metric_info 6 / column_metric ≥6
- [x] Qdrant：column 向量 ≈40 / metric 向量 6
- [x] ES：取值文档 ≥30（大区、城市、品类、会员等级、渠道、门店名）
- [x] 两遍数量完全一致

## T5 · 回归与文案

1. 更新 `test_agent_e2e.py` 的 6 个问题为零售场景：
   - 华东区 2025 年的销售额是多少？
   - 哪个品类的销售额最高？
   - 钻石会员贡献了多少销售额？
   - 各渠道的订单量分布如何？
   - 2025 年第三季度的客单价是多少？
   - 复购率是多少？
2. 更新 README 与 AGENTS.md 的业务描述（旅游 → 连锁零售）
3. 跑 Mock 2 例 + 零售版 E2E 6 题

**验收**
- [x] Mock 2/2 通过
- [x] E2E 6 题全部返回结果，且**不再是清一色 1998/299**
- [x] SSE 四字段无变化（stage/sql/result/error）
- [x] `dw_reader` 执行 INSERT 仍返回 1142
- [x] README / AGENTS 中不再出现"旅游""跟团游""游客数"

## DoD

- [x] proposal 验收总纲 7 条全部满足
- [x] progress.md 有 T1–T5 记录（含关键 SQL 输出）
- [x] 无代码逻辑改动（仅脚本与配置）
