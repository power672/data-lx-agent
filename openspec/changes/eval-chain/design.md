# 设计：eval-chain

## 1. 用例文件结构（eval/cases_chain.yaml）

- id / question / judge / gold_sql / known_fail / as_of
- gold_sql 现场执行取期望值，不硬编码数字（数据重灌后仍成立）
- C07 无 gold_sql，只有 judge: refused

## 2. gold 来源（手写，不接受模型输出）

| id | 口径要点 |
|---|---|
| C01 | 长沙门店按 2026-11 销售额降序，取前 3 |
| C02 | 膨化金额 ÷ 总金额 × 100 |
| C03 | 单店名精确匹配 + 月份区间 |
| C04 | 全量 GMV，月份区间 |
| C05 | GMV ÷ 去重订单数 |
| C06 | 不存在的门店名，期望 0 行 |
| C08 | 品类分组，金额降序取前 3 |
| C09 | 组织用 dim_org.path 前缀（/HQ/R01/），**不用 parent_id** |
| C10 | 周口径用 dim_date.week_key='2026-W49'，**不用日期区间** |

## 3. run_eval.py 扩展点

- 支持 known_fail：照常执行，结果分栏统计，不计入通过率
- 新增 ranking、empty 判定（exact/rows/one_of/refused 已有）
- 输出：总通过率（不含 known_fail）、护栏 8 条明细、known_fail 2 条现状、每条耗时

## 4. 不做什么

- 不改 app/**、不改旧用例、不引入新依赖
