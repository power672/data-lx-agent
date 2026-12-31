# 坪效 sales_per_sqm 口径分母：只算本期有数据的门店

## Why

L1 数据下 **C26（2026 年 11 月坪效）0/3**（`eval/results/20261230-220814.json`）：

- `sales_per_sqm` 的 formula 分母是 `(SELECT SUM(area_sqm) FROM dw.dim_store)`
  → 全量 300 店面积 **40,890㎡**，含 15 家已闭店 → 算得 **101.39**
- gold 走 `dws_store_day JOIN dim_store`，只算本期有数据的 **285 店** → **106.1291**

L0 时 100 店全在营，两者一致（107.69）；L1 造出 15 家闭店后才分叉。
**判定：gold 对，formula 错** —— 分母面积应与分子同源（本期有数据的门店）。
闭店面积不参与本期营收，就不该进本期坪效的分母。

## What Changes

只改 `data-lx-agent/conf/meta_config_chain.yaml` 的 `sales_per_sqm`（24 个指标里只动这 1 个）：

1. **formula**：把全表子查询
   `(SELECT SUM(area_sqm) FROM dw.dim_store)`
   换成 **「本期有数据的门店」子查询**：
   ```
   (SELECT SUM(dw.dim_store.area_sqm) FROM dw.dim_store
     WHERE dw.dim_store.store_id IN (SELECT DISTINCT store_id FROM dw.dws_store_day
                          WHERE date_id BETWEEN 本期起 AND 本期止))
   ```
   并在末尾注明「（分母面积只算本期有数据的门店，与分子同源；不得用全表 SUM(area_sqm)）」。
   ⚠️ **不写死 285 这类数字** —— 口径要随数据变，用「本期有数据的门店」这种结构表述。
   写法沿用同文件 `ytd` 的准 SQL 风格（`BETWEEN 年初 AND 今日` → 这里 `BETWEEN 本期起 AND 本期止`）。

2. **description**：在讲「有数据的营业日数」的那句之后补一句：
   「门店面积同样只算本期有数据的门店，不得用全表 SUM(area_sqm)（会把已闭店面积算进去）。」
   同时把开头「÷ 去重后总面积」改为「÷ 本期有数据门店的总面积」、口径串同步替换。

3. **测试夹具同步**（`tests/test_metric_aware_table_protection.py:100`、
   `tests/test_metric_formula_to_agent.py:147` 自称「配置原文」的 formula 串）→ 跟到新口径。
   `_needs_date_warning` 判据不变（新 formula 仍含 `COUNT(DISTINCT` 与 `date` → 警告照挂）。

4. **知识库重建**：`build_meta_knowledge -c conf/meta_config_chain.yaml`
   → 确认 `metric_info` 的 payload 里 `sales_per_sqm.formula` 是新文字。

## 不做

- 不改 gold（gold 本就是对的：`SUM(gmv)/SUM(s.area_sqm)` 走 `dws_store_day JOIN dim_store`）
- 不改 `enabled`（仍 17 启用）、不改指标数（24）、不改 `closure_rate`
- 不改 `openspec/specs/`（`metric-governance` 的那条 Scenario 是「举例」性质：
  它只断言此类 formula 会触发天数分母警告，新 formula 仍含 `COUNT(DISTINCT date_id)`
  与 `date` → 警告仍触发，无需改基线）
- 不动 `eval/cases_chain.yaml`、不动数据、不改节点数（18）、不改归档数（84）、
  不改三态（55/23/0/78）、不做 git 写操作

## 验收

| # | 检查 | 期望 |
|---|---|---|
| 1 | `pytest tests/ -q` | 435 passed |
| 2 | `build_meta_knowledge -c conf/meta_config_chain.yaml` | 重建成功（column 72 / metric 17） |
| 3 | 直接查 meta 库 payload | `sales_per_sqm` 的 formula 是新文字 |
| 4 | `run_eval --only C26 --runs 3` | **3/3**（分母只算 285 店） |
| 5 | 八条探针 | 全 PASS |
| 6 | `check_evidence --specs` | **55 / 23 / 0 / 78** 不变 |
