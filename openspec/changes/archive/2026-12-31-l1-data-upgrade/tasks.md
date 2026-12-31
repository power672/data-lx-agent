# 任务清单

## 〇、记基线（改任何东西之前）

- [x] L0 manifest sha256 = `697dd4ab886595baa92d72cbdf73f62caaf0579a292b06f9bbb1ce004d141778`
- [x] 最新 full eval JSON = `data-lx-agent/eval/results/20261229-205115.json`
      （`--runs 3`，total 41，pass@3 41/41，pass^3 34/38，未测 3 = C09/C11/C22，flaky 4 = C02/C18/C19/C33，known_fail C13）
- [x] pytest 430 · 三态 55/23/0/78 · 归档 83 · 节点 18 · 指标 24（17 启用）
- [x] 新建 `openspec/changes/l1-data-upgrade/`（proposal.md + tasks.md + `.openspec.yaml` `skip_specs: true`）

## 一、改数据之前先改这些

### a) `tests/test_disabled_metrics.py`：closure_rate 从 FAIL → 提示 Owner 复核

- [x] `REOPEN_CHECKS["closure_rate"]` 的重开条件语义改为「提示复核」（warn / 记待复核，**不删这条测试**）
- [x] docstring 写明：L1 有 15 家闭店；见 `roadmap/11` 的 closure_rate 待升级项
- [x] `yoy` / `sssg` 仍保持 `FAIL` 语义（缺 2025 数据 → 仍成立，不该放宽）
- [x] 反向验证：有闭店时不再 `pytest.fail`，而是打印 WARNING + 记入复核清单

### b) `conf/meta_config_chain.yaml`：closure_rate 说明

- [x] `disabled_reason` → 「L1 已有闭店数据；口径 / 评测未验收，暂不启用（见 roadmap/11）」
- [x] **`enabled` 仍 `false`**（保持 17 启用；探针② 17/17、探针⑥ 第 13 组不变）

### c) `eval/cases_chain.yaml`

- [x] C38：问句「2026 年第三季度」→ 换到 L1 之前（**2025 年第三季度**），gold_sql 日期
      `20260701~20260930` → `20250701~20250930`，注释同步
- [x] `GROUP BY s.store_name` → `GROUP BY s.store_id, s.store_name`（C01；等价，见 proposal 二.2）
- [x] 其余引用 `store_name` 的 gold（C03/C06/C31 等 WHERE 条件）核对：单店过滤，重名下
      仅「长沙老城区店」/「火星一号店」有歧义风险 → 长沙无重名、火星一号店不存在（→ 仍 empty）

### d) `eval/run_eval.py`：结果 JSON 加数据版本

- [x] 结果 JSON 顶层加 `data_profile`（如 `L1`）与 `data_version`（manifest 的 sha256）
- [x] 从 manifest 读（`data/chain_l1/manifest.json` 优先，回退 `chain_l0`；找不到则为 `None`）
- [x] 单测：不依赖真实文件，用临时 manifest 验证读得到字段

### e) proposal 写清 4 个已知坑 + 2 个决策

- [x] 闭店 / 重名 / 知识库 / C38；决策：closure_rate 不启用、重名接受 GROUP BY 用 store_id

## 二、造数

- [x] 造数前记 binlog 现状（`SHOW BINARY LOGS` 1.5GB+，`expire_logs_days=0`）
- [x] （可选）临时关 binlog 或 RESET MASTER —— 做前确认、做完恢复
- [x] `uv run python -m app.scripts.seed_chain_data --stores 300 --days 90 --orders-per-day 300 --end-date 20261208 --out data/chain_l1`
- [x] `check_seed_data --manifest data/chain_l1/manifest.json` 对账
      （300 店 / 285 营业 / 15 闭店；9,747,652 单 / 44,784,840 行 / dws 25,650）
- [x] 重建知识库 `build_meta_knowledge -c conf/meta_config_chain.yaml`

## 三、评测

- [x] 全量 `--runs 3` → 记 pass@3 / pass^3 / 未测 / flaky / ENV
      （`eval/results/20261230-220814.json`：pass@3 38/41 · pass^3 32/40 · 未测 1 C11 · flaky 5 · 3 失败）
- [x] 失败逐条看：数据变导致的预期变化 vs 真回归（结论写回）
      （C08/C33 是 `fact_order_line` 全扫 60s 超时；C26 是坪效 formula 分母含 15 家闭店面积，101.39 vs 106.13）

## 四、文档数字（只改真变了的，先核）

- [x] AGENTS / README / 11 / roadmap README / 01 / 03 的 R05 / 06 的造数命令 / 16 的月环比
- [x] 100→300 店、30→90 天、118 万→~975 万、543 万→~4,478 万、W46–W50→W37–W50、
      「L1 未实施」→ 已实施、月环比 ❌→✅

## 五、验收

- [x] `pytest tests/ -q`
- [x] 八条探针 PASS
- [x] `check_evidence --specs` → 55/23/0/78
- [x] 交回：新 manifest 关键值 / 对账 / 评测数字 / 改过的文件 / 探针 / `git status`
