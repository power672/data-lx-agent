# L1 能力探测集：在 42 条护栏之外，摸清「L1 数据下还能答什么、答不住什么」

## Why

`cases_chain.yaml` 的 42 条护栏回答的是「**该答对的是否还答对**」（回归守护），
不回答「**L1 数据换进来之后，能力边界在哪**」——尤其：

- 多期对比 / 自然周 / 节假日 / 促销日 / 会员日 这类 L1 才有的问法，护栏里没有；
- 品类 × 区域 / 渠道 × 品类 / 大区 × 品类 这类多维交叉，护栏里没有；
- 「那华南呢」指代承接（M3 R23）只有静态判断，没有真实链路证据；
- 明细月度聚合在 60s 语句超时下会不会挂（M5 规模证据），护栏没覆盖。

本变更**只做探测**：新增一份独立的探测集 `eval/cases_explore.yaml`
（15 条 P01–P14 + P04b），跑 `--runs 1` 冒烟 + `--runs 3` 正式，跑 M3 选表比对、
M3 多轮（真实服务 smoke）、M5 五条多维交叉，把结果如实写进 `report.md`，
给 03 路线图 M3 / M5 补一条「探测结果」证据。

**边界（本变更不做的事）**：

- **不进** `eval/cases_chain.yaml`（42 条基线一条不动）
- **不进** GATE（`--limit` 子集 → `[GATE] SKIP (subset)`，exit 0；不改门禁）
- **不改** pass@k 数字（报告与文档里不写新的 pass@k 口径）
- 不改 prompt / 节点 / 指标口径 / 数据 / 基线（10 份 `specs/` 不动）
- 不改归档数（85）、不改三态（55/23/0/78）、不做 git 写操作

## What Changes

### 一、新增 `data-lx-agent/eval/cases_explore.yaml`（15 条，237 行）

- 顶层 list，每条：`id / category: explore / judge / expect_outcome: data /
  enforcement: warn / question / as_of: "2026-12-09" / known_fail: false / gold_sql`
- 判据类型沿用 `run_eval.py` 既有实现：`exact`（标量 ±0.01）、`ranking`（名称列 + 数值列，行序严格）
- 15 条对应 L1 解锁的 10 类问句：环比涨跌（P01/P03/P04/P04b/P14）、跨月区间（P02）、
  自然周（P05/P06/P07）、大区排名（P09）、区域下钻城市（P08）、区域 × 品类（P10）、
  品类环比（P11）、渠道占比（P12）、门店类型占比（P13）
- 文件头注释写明「非基线 / 不进 GATE / 不进 pass@k / 结果见 report.md」
- 补充：`tests/test_known_fail_reason.py` 的 `glob('eval/cases*.yaml')` 会扫到它
  （要求 ≥3 文件 + 顶层 list + `known_fail: false` 合规）→ 写后实测 `pytest` 仍 435 passed

### 二、跑（结果落 `eval/results/`，被 `.gitignore` 忽略不入库）

1. 冒烟 `--runs 1 --limit 99` → `eval/results/20261231-133415.json`（11 PASS / 4 FAIL）
2. 正式 `--runs 3 --limit 99` → `eval/results/20261231-135927.json`
   ⚠️ **该轮被 LLM 端点故障污染（不作能力数字）**：r2 15/15 `Connection error.`、r1 多条 `Request timed out.` /
   `Connection error.`；只用 r0/r1 的有效观察（不引用 `pass_at_k 6/15` / `flaky 6` 这类数字）
3. M3 选表：用每轮 SQL 的 `FROM / JOIN` 表名与 `gold_sql` 表名比对（r0/r1/r3 日志 + r3 JSON）
4. M3 多轮：真实服务（`main.py`）+ `mint_token.py --persona hq_admin` +
   `smoke_query.py` 同 thread 两次（T1 那华南呢 / T2 华东和华南差多少 / T3 饮料呢）
5. M5 五条多维交叉：同一条真实链路 smoke 各跑一次（含预期 3024 的两条单独记录）

### 三、记录

- `openspec/changes/l1-capability-probe/report.md`：15 条探测表
  （id / question / round_marks / 判定 / 归因（口径·选表·时间·规模·指代））
  + M3 选表表名比对表 + M3 多轮两次对话与结论 + M5 五条结果 + 局限
- `openspec/roadmap/03-迭代路线图与明细.md`：M3（R22–R29 段）与 M5（R38–R41 段）
  各补一段「探测结果（l1-capability-probe，2026-12-31）」引用块，**状态列不动**
  （探测不改「未实施」的事实）
- `openspec/roadmap/11-进度总览.md`：提能力 ⑤⑥ 两条未实施项各补一句探测结果；
  **三态 3 处副本与 14 组数字不动**
- `README.md:93`「进行中 0」、`AGENTS.md`「- **进行中**：无」→ 改为在途 1 个
  `l1-capability-probe`（探针⑥不校验这两处，但文字须真实）
- `AGENTS.md` 评测命令区补一行探测集跑法（`--file eval/cases_explore.yaml --limit 99`）

## 风险与让步

- `--runs 3` 第 2 轮（r2）全部 15 条因 LLM 端点 `Connection error.` 失败，
  6 条 flaky PASS 是「r0+r1 通过、r2 环境错」——**归因为环境，不计能力**，
  报告里逐条标注有效轮数
- 多轮与 M5 依赖本地 FastAPI 服务（`main.py`）；已实测在线并跑通，跑完停服
