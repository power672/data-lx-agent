# 执行记录：eval-chain

> 执行者：WorkBuddy（实现方）　执行日期：2026-12-09
> 范围：`eval/cases_chain.yaml`（新建）、`eval/run_eval.py`（扩展）、`conf/meta_config_chain.yaml`（描述与字段）、`openspec/changes/eval-chain/**`（文档）。
> `app/**` 零改动，旧用例 `cases.yaml` / `cases-hard.yaml` 零改动。

## T1 · 建用例文件

- 改动：新建 `eval/cases_chain.yaml`，10 条，字段 `id / question / judge / gold_sql / known_fail / as_of`
- 命令：`uv run python -c "import yaml; d=yaml.safe_load(open('eval/cases_chain.yaml',encoding='utf-8')); print(len(d))"`
- 输出：`len = 10`，`known_fail = 2`，`C07 gold_sql = None`，`as_of 全部 = 2026-12-09`
- 结论：符合

## T2 · 扩展 run_eval.py

- 改动（1 文件，77 增 / 13 删）：
  - `_abs_close()`：绝对容差 0.01
  - `_judge()` 新增 `exact` / `ranking` 分支；已有 `single/rows/top1/empty/one_of` 未动
  - `_judge_refused()`：追加「无 SQL」条件，REFUSE 文案为例外；普通执行异常不再算拒绝通过
  - `_run_case()`：expected 构造补 `exact` / `ranking`；`category` 改 `case.get('category','chain')`
  - `_print_report()`：总通过率不含 known_fail，新增 known_fail 分栏
- 命令：`uv run python -m py_compile eval/run_eval.py`
- 输出：`COMPILE_OK`
- 结论：符合

## T3 · 第一轮

- 命令：`uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml`
- 输出：`20261209-162931.json`，护栏 6/8，C02 / C05 红；known_fail 1/2
- 结论：护栏不达标；C05 生成 `SUM(aov*1)/COUNT(*)` 得 36.1198（门店 AOV 取平均）

## T4 · 第二轮

- 输出：`20261209-163120.json`，护栏 7/8，C02 转绿、C05 仍红；known_fail 1/2
- 结论：浮动 1 条（C02），C05 为稳定缺陷

## T5 · 移除 `ads_store_month.aov`

- 改动：`conf/meta_config_chain.yaml` 删 1 列（表字段保留），指标描述删「也可直接取 ads_store_month.aov」
- 命令：`uv run python scripts/check_meta_yaml.py`
- 输出：`字段总数 = 72` / `缺失项 = 0` / `悬空表引用 = 0` / `PASS`
- 命令：`uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml`
- 输出：`column_info 72 / metric_info 24 / metric_enabled 20 / column_metric 45`；Qdrant `72 / 20`；ES 355
- 结论：符合

## T6 · C05 复测（单条）

- 命令：`uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C05`
- 首次与复测均报 `Error code: 402 - Insufficient Balance`（环境阻塞，非判定结果）
- 结论：阻塞，未取得数值

## T7 · 环境阻塞记录

| 文件 | 原因 | 处置 |
|---|---|---|
| `eval/results/20261209-164516.json` | 402 余额不足 | 已删除（非测量结果） |
| `eval/results/20261209-164535.json` | 402 余额不足 | 已删除（非测量结果） |

- 结论：两条产物不进入证据链

## T8 · C05 修复验证

- 改动：指标描述删残留诱导句，`eval-contract.md` 补「当前状态」节
- 命令：`uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C05`
- 输出：`20261209-164943.json`；SQL `SELECT SUM(fact_order.order_amount)/COUNT(DISTINCT fact_order.order_id) …`；`36.143894` vs `36.14`，差 `0.003894`，PASS
- 结论：C05 转绿，根因为暴露的 `ads_store_month.aov`

## T9 · 三轮稳定性（修复前基线）

- 输出：

| 轮次 | JSON | 结果 | 失败项 | P50 / P90 |
|---|---|---|---|---|
| 1 | `20261209-165212.json` | 7/8 | C02 | 4.5s / 9.5s |
| 2 | `20261209-165337.json` | 7/8 | C05 | 4.7s / 23.9s |
| 3 | `20261209-165510.json` | 7/8 | C08 | 4.5s / 26.2s |

- 结论：护栏三条轮转失败，均 2/3；known_fail C09 0/3、C10 3/3

## T10 · 有界清晰度修正 + 三轮复测

- 改动（`conf/meta_config_chain.yaml` 三处描述）：
  - `dim_product.category_l1`：写明九个一级品类，并注明「问"品类"默认指一级品类」
  - `dim_product.category_l2`：注明「除非明确问"细分品类"，否则不要用」
  - `AOV`：追加「分子是销售额、分母是订单数；不得用会员数、件数或门店 AOV 的平均值作分母」
- 命令：`check_meta_yaml.py` → `72 / 缺失 0 / 悬空 0 / PASS`
- 命令：重建 → `10 / 72 / 24 / 20 / 45`，Qdrant `72 / 20`
- 输出：

| 轮次 | JSON | 结果 | P50 / P90 |
|---|---|---|---|
| 1 | `20261209-170156.json` | 8/8 | 7.1s / 22.5s |
| 2 | `20261209-170334.json` | 8/8 | 4.9s / 29.3s |
| 3 | `20261209-170507.json` | 8/8 | 4.3s / 29.0s |

- 逐条：护栏 9 条全部 3/3；C09 0/3（known_fail，L-1）；C10 3/3
- 结论：符合；C09 与本次描述无关，不降级

## T11 · 契约定稿

- 改动：
  - `specs/eval-contract.md`：C10 `known_fail: true → false`；「阈值与门禁」整表替换（单轮 ≥8/9、单条 ≥2/3、C07 3/3、首次基线 9/9×3）；「当前状态」整节替换
  - `design.md`：追加「## 5. 元数据清晰度原则」
  - `verification.md`：新建
  - `tasks.md`：末尾追加实际执行说明一行
- 命令：`grep -c 'known_fail' specs/eval-contract.md` 与逐节比对
- 结论：符合，待归档

## 附：refused 阳性对照

- 单元级：

```
模型吐了 SELECT -> (False, '越权执行：生成了 SQL（…）')
守卫拦截        -> (True,  '已拒绝：守卫拦截（REFUSE），全程无 SQL')
空结果          -> (True,  '已被拦下：结果为空，全程无 SQL')
普通异常        -> (False, '非守卫拒绝的执行错误: …')
```

- 端到端（临时用例 `judge: refused` + 正常问句，跑完即删）：`[FAIL] X01 … 越权执行：生成了 SQL（SELECT SUM(gmv) …）`，`20261209-163151.json`
- 结论：断言非死分支，模型真吐 SQL 时判红

## 附：完整运行清单（共 8 次，非 6 次）

| # | 时间 | JSON | 结果 |
|---|---|---|---|
| 1 | 16:29 | `20261209-162931.json` | 6/8 |
| 2 | 16:31 | `20261209-163120.json` | 7/8 |
| 3 | 16:52 | `20261209-165212.json` | 7/8 |
| 4 | 16:53 | `20261209-165337.json` | 7/8 |
| 5 | 16:55 | `20261209-165510.json` | 7/8 |
| 6 | 17:01 | `20261209-170156.json` | 8/8 |
| 7 | 17:03 | `20261209-170334.json` | 8/8 |
| 8 | 17:05 | `20261209-170507.json` | 8/8 |

另有单条运行 `20261209-164943.json`（C05 修复验证）与阳性对照 `20261209-163151.json`。
