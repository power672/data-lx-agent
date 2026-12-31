# 任务清单

## 一、改 conf/meta_config_chain.yaml 的 sales_per_sqm（只动这一个指标）

- [x] formula：全表子查询 `(SELECT SUM(area_sqm) FROM dw.dim_store)` →
      `(SELECT SUM(dw.dim_store.area_sqm) FROM dw.dim_store WHERE dw.dim_store.store_id IN (SELECT DISTINCT store_id FROM dw.dws_store_day WHERE date_id BETWEEN 本期起 AND 本期止))`
      + 括注「（分母面积只算本期有数据的门店，与分子同源；不得用全表 SUM(area_sqm)）」
      —— 不写死 285 这类数字，用「本期有数据的门店」结构表述；写法沿用 `ytd` 的准 SQL 风格
- [x] description：开头「÷ 去重后总面积」→「÷ 本期有数据门店的总面积」；口径串同步换；
      在「有数据的营业日数」那句之后补「门店面积同样只算本期有数据的门店，不得用全表 SUM(area_sqm)（会把已闭店面积算进去）」
- [x] 其余 23 个指标一个字没动（`git diff` 仅 2 行：desc + formula）；`enabled` 仍 17
- [x] ⚠️ 别名修正：首版子查询用短别名 `s`（`SUM(s.area_sqm) FROM dw.dim_store s`）→ 撞
      `spec_verifiers.yaml` 的 `metric-governance#指标口径（formula）`（sql：启用指标 formula 里
      `(SUM|COUNT|AVG|MAX|MIN)\([a-z]\.` 计数须为 0）→ BROKEN「实际=1 期望=0」。
      把子查询改为全限定列名 `SUM(dw.dim_store.area_sqm) FROM dw.dim_store WHERE dw.dim_store.store_id IN (...)`
      （不改验证器、不改 specs/），同步 2 个测试夹具与文档文字后重建知识库

## 二、测试夹具同步（自称「配置原文」的 formula 串）

- [x] `tests/test_metric_aware_table_protection.py:100-103` 的 `_sales_per_sqm().formula` → 新口径
- [x] `tests/test_metric_formula_to_agent.py:145-148` 的 `sales_per_sqm.formula` → 新口径
- [x] 受影响的 3 个测试文件 `pytest -q` → **50 passed**（条数不变）
- [x] `_needs_date_warning` 判据仍成立（新 formula 仍含 `COUNT(DISTINCT` 与 `date` → 天数分母警告照挂）

## 三、重建知识库

- [x] `uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml`
      → 2m43s；table_info 10 / column_info 72 / value_info 358 / metric_info 24 / column_metric 45；
      17 个启用指标向量化（7 个停用跳过，含 closure_rate）
- [x] 直查 `meta.metric_info`：`sales_per_sqm.formula` = 新文字 ✓
- [x] 直查 Qdrant `data-lx-agent-metric`（17 点）：`sales_per_sqm` payload 的 `formula` / `description` = 新文字 ✓

## 四、重测 C26

- [x] `uv run --env-file .env python eval/run_eval.py --only C26 --runs 3`
      → **PASS 3/3**（r0/r1/r2 全过），实际 106.1290677862，期望 106.1291（容差 0.01）
      → 结果 JSON `eval/results/20261231-093913.json`；`[GATE] SKIP (subset)`
- [x] 模型 SQL 的分母形态（三轮同一形态）：
      ```sql
      SELECT SUM(d.gmv) / COUNT(DISTINCT d.date_id) / (
          SELECT SUM(s.area_sqm) FROM dw.dim_store s
          WHERE s.store_id IN (
              SELECT DISTINCT store_id FROM dw.dws_store_day
              WHERE date_id BETWEEN 20261101 AND 20261130
          )
      ) AS sales_per_sqm
      FROM dw.dws_store_day d
      WHERE d.date_id BETWEEN 20261101 AND 20261130;
      ```
      → 分母走「本期有数据的门店」子查询（不再是全表 SUM）；`inject_scope` 注入 2 处（stores=300）

## 五、文档同步

- [x] `openspec/roadmap/11-进度总览.md:233` 坪效待升级项 → 首格加 `~~…~~ ✅ **已修复**`，
      末格补修复说明 + 变更名 `sales-per-sqm-denominator`
- [x] `roadmap/11` 待升级项计数（机械重数）：数据行 77、已关闭 **8 → 9**、有效 **69 → 68**
- [x] `TEMP-work-plan.md` 三处计数（`:5` / `:26` / `:542-546` / `:603` / `:605`）同步为 77 / 9 / 68
- [x] `openspec/roadmap/03-迭代路线图与明细.md`「03 之外新增」加一行「口径修正」
      （`sales-per-sqm-denominator`，不在 46 项内：46 项没有「指标口径文字修正」这一类）
- [x] `AGENTS.md:134` / `README.md:145` / `roadmap/README.md:183-186`：
      3 条失败改为「C08 / C33 2 条未修 + C26 已由 `sales-per-sqm-denominator` 修复（C26 单测 3/3）」
      —— 全量评测数字仍写 **38/41**（未重跑全量，不编新数）

## 六、验收

- [x] `pytest tests/ -q` → **435 passed**
- [x] `check_contracts.py` 八条 → 全 PASS
- [x] `check_evidence --specs` → **55 / 23 / 0 / 78** 不变
- [x] 未做 git 写操作；未改 `archive/`；未改 `openspec/specs/`
