# 任务清单

## 一、落文件 `eval/cases_explore.yaml`（15 条，237 行）

- [x] 新建 `data-lx-agent/eval/cases_explore.yaml`（顶层 list；15 条 P01–P14 + P04b）
- [x] 每条字段：`id / category: explore / judge / expect_outcome: data / enforcement: warn /
      question / as_of: "2026-12-09" / known_fail: false / gold_sql`
- [x] `judge` 只取既有类型：`exact`（±0.01）/ `ranking`（名称列 + 数值列，行序严格）
- [x] 文件头注释写明：非基线 / 不进 GATE / 不进 pass@k / 不进 42 条分母 / 结果见 report.md
- [x] `cases_chain.yaml`（42 条）不动；不改 gate / prompt / 指标口径 / 数据 / 基线
- [x] 写后 `pytest` 仍 435 passed（`test_known_fail_reason.py` 的 `glob('eval/cases*.yaml')` 扫到新文件，合规）

## 二、跑（结果落 `eval/results/`，已 gitignore）

- [x] 写前基线：`pytest` 435 passed / 八条探针 8/8 PASS / `check_evidence --specs` 55/23/0/78
- [x] `--runs 1` 冒烟：`uv run --env-file .env python eval/run_eval.py --file eval/cases_explore.yaml --limit 99 --runs 1`
      → `eval/results/20261231-133415.json`（`[GATE] SKIP (subset)`；total 15 / passed 11 / 4 FAIL）
- [x] `--runs 3` 正式：同上 `--runs 3` → `eval/results/20261231-135927.json`
      ⚠️ **该轮被 LLM 端点故障污染 → 不作能力数字**（r2 15/15 `Connection error.`、r1 多条 `Request timed out.`）；
      结果 JSON 的 `passed / pass_at_k / pass_caret_k / flaky_count` 只作过程记录
- [x] 逐轮统计（分开列）：r0 9P+1D+5F（有效）；r1 8P+7F（有效，扣环境 4 条后 11 条有效判定）；
      **r2 15F（全 `Connection error.`）→ 无效**
- [x] 按有效轮 r0/r1 判：≥2 轮错（均错）= 稳定失败 → P04b / P09 / P11 三条；不引用 `pass_at_k 6/15` 这类汇总

## 三、M3 选表比对

- [x] 从每条 SQL 解析 `FROM / JOIN` 表名（r0/r1/r3 日志 + r3 JSON）
- [x] 与 `gold_sql` 表名逐条比对（P01–P14）
- [x] 结论：**无稳定选错表**；问题集中 ① 品类×区域/月环比只能走 `fact_order_line`
      明细（KB 不含 `dws_store_cate_day`）→ 3024；② 大区层级过滤错（`o.level=2` /
      `o.org_type='大区'` 对挂 level=4 的城市节点）→ 空结果

## 四、M3 多轮（真实服务 smoke）

- [x] 起服务：后台 `uv run --env-file .env python main.py`（`GET /health` → ok）
- [x] 签 token：`uv run python scripts/mint_token.py --persona hq_admin`
- [x] T1 thread `mt-t1`：Q1「2026 年 11 月华东大区销售额多少」→ 47823054.10；
      Q2「那华南呢」→ 29310662.30 ✅ 答对
- [x] T2 thread `mt-t2`：Q1「2026 年 11 月各大区销售额从高到低排名」→ `[]`（首问失败）；
      Q2「华东和华南差多少」→ 华东 47823054.10 / 华南 29310662.30 / 差额 18512391.80 ✅ 答对
- [x] T3 thread `mt-t3`：Q1「2026 年 11 月膨化品类卖了多少钱」→ 3024；
      Q2「饮料呢」→ 3024（品类已切对、时间窗继承对，仅明细月度聚合超时）
- [x] 观察点记录：接续问 `resolve_time` 未识别、`extract_keywords` 抽到 `['华南','那华南呢']`、
      `recall_metric` 召回 `['target_achievement']`（首问 `['GMV']`）→ 召回按原句（R23 现状）；
      生成靠 chat_history 补全 → 答对

## 五、M5 五条多维交叉（真实服务 smoke，各跑一次）

- [x] M5-1「2026 年 11 月上海各品类销售额前 5」→ ✅ 5 行（膨化 2714052.23 …辣条 1604562.76），72.0s
      （模型走 `fact_order_line` 明细但只 1 城市，随单过）
- [x] M5-2「2026 年 11 月各渠道各品类销售额前 5」→ ✗ 3024（`fact_order_line ⋈ fact_order ⋈ dim_channel`，135.3s）
- [x] M5-3「2026 年 11 月各大区各品类销售额」→ ✗ 空结果（`JOIN dim_org o ON ... AND o.level = 2`，
      同 P09 层级口径；57.6s）
- [x] M5-4「2026 年 11 月华东大区比 10 月涨了百分之多少」→ ✅ 3.59（`dws_store_day` + `o.path LIKE`，19.1s）
- [x] M5-5「2026 年 11 月哪些品类销售额比 10 月下滑」→ ✗ 3024（`fact_order_line` 两月对比，94.5s；
      且业务上 9 品类全部上涨 → gold 为空）

## 六、记录与文档同步

- [x] `openspec/changes/l1-capability-probe/proposal.md`（含 `## Why` / `## What Changes`）
- [x] `openspec/changes/l1-capability-probe/report.md`：15 条探测表（id / question /
      round_marks / 判定 / 归因）+ M3 选表表 + M3 多轮 + M5 + 局限
- [x] `openspec/roadmap/03-迭代路线图与明细.md`：M3 段（R22–R29 后）与 M5 段（R38–R41 后）
      各补一段「探测结果」引用块；状态列不改
- [x] `openspec/roadmap/11-进度总览.md`：提能力 ⑤⑥ 两条各补一句探测结果；
      三态 3 处与 14 组数字不动
- [x] `README.md:93`「进行中 0」→ 在途 1 个 `l1-capability-probe`
- [x] `AGENTS.md`「- **进行中**：无」→ 在途 1 个 `l1-capability-probe`
- [x] `AGENTS.md` 验证命令区补探测集跑法一行（不新增数字句式，避免探针⑥「恰好 1 处」）

## 七、收尾与验收

- [x] 停后台 FastAPI 服务（跑完 T1–T3 与 M5 后停止）
- [x] `pytest tests/ -q` → 435 passed
- [x] `python scripts/check_contracts.py` 八条 → 8/8 PASS（[4/8] 1 个在途变更全勾、
      [5/8] 1 个在途变更均合规、[6/8] 14 组一致 + 三态 3 处一致、[8/8] 0 命中）
- [x] `python scripts/check_contracts.py --self-test` → PASS
- [x] `python scripts/check_evidence.py --specs` → 55/23/0/78 BROKEN 0 PASS
- [x] 交回 7 项（新文件行数+样例 / r1 冒烟 / r3 结果表 / M3 选表 / M3 多轮 / M5 五条 / git status）
- [x] 不做 git 写操作
