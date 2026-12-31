# roadmap · 索引

> 这个目录记录**项目怎么一路走过来的**，以及**现在该看哪一份**。
> 要干活先读 `11-进度总览.md`；要看历史读「历史快照」组，那些文档描述的不是现状。

## 一、文档地图（一页入口）

| 想知道什么 | 看这份 | 说明 |
|---|---|---|
| **现在到哪** | [`11-进度总览.md`](11-进度总览.md) | 第一部分「当前状态」：分层状态、六阶段、能答不能答、已知限制、下一步；第二部分「状态演进」：按阶段快照；附录 A：2026-12-09 的现状与目标架构（当时） |
| **路线 + 脚印** | [`03-迭代路线图与明细.md`](03-迭代路线图与明细.md) | 46 个迭代项逐项带「状态 / 证据」；末尾「执行进度（2026-12-30）」「设计演进（经验沉淀）」。**2026-12-30 起是活文档** |
| **当初怎么设计** | 专题设计（**历史，不是现状**） | 逐份一行，见下表 |
| **规则 / 验收** | [`07`](07-设计与评审机制.md) / [`13`](13-新项目开工清单.md) / [`06`](06-落地执行清单.md) / [`15`](15-AI协作失效模式.md) / [`14`](14-文档同步对照.md) | 分工·交付格式·归档流程 / 通用判据 / 验收命令 / 失效模式 / 文档同步对照 |
| **变更史** | [`openspec/changes/archive/`](../changes/archive/) | 87 个归档变更；时间线见本文 §二 |

### 当初怎么设计（专题设计，**历史，不是现状**）

| 文档 | 日期 | 描述的是什么 |
|---|---|---|
| [`01-业务背景与场景建模.md`](01-业务背景与场景建模.md) | 2026-12-09 | 业务背景设定（未变） |
| ~~`02-现状评估与目标架构.md`~~ | 2026-12-09 | **已并入 `11-进度总览.md` 附录 A**（2026-12-30）；本文件只留 3 行存根，旧链接不断 |
| [`04-评测方案与用例设计.md`](04-评测方案与用例设计.md) | 2026-12-10 | 7 层 80 条场景集（目标设计 80 条，**实际 42 条**） |
| [`08-设计-M0-5-指标口径与知识库重建.md`](08-设计-M0-5-指标口径与知识库重建.md) | 2026-12-10 | 知识库重建设计稿（已实施：chain-knowledge-base） |
| [`09-规范升级方案-v2.md`](09-规范升级方案-v2.md) | 2026-12-10 | 为什么要把基线与铁律升级（已实施：B0） |
| [`12-OpenSpec对齐评估.md`](12-OpenSpec对齐评估.md) | 2026-12-10 | OpenSpec 对齐的三轮实验、"过早放弃"的复盘、changelog 机制的退役 |
| [`16-流式终止与超时设计.md`](16-流式终止与超时设计.md) | 2026-12-18 | 三期方案（止血 → 契约 → 穿过边界测试）；三期均已完成 |

> 另两份非设计类，按旧入口保留：
> [`05-简历映射与改写.md`](05-简历映射与改写.md)（个人材料，数字基于旧口径，用前须更新）、
> [`00-索引与合规.md`](00-索引与合规.md)（与基线的冲突及处理；B0/B1/B3 已完成，B2 未启动）。
> `10-状态与下一步.md` 已于 2026-12-11 合并进 `11`，不再单列。
> 探针不覆盖 roadmap，故本文靠人工维护。

---

## 二、迭代时间线（87 个归档变更）

### 阶段一：2026-12-05 · 初建期（16 个）

把 NL2SQL + RAG 的骨架搭起来：

`lingxi-agent`（主骨架）、`foundation-layer`（底座）、`api-interface`（SSE 接口）、
`meta-knowledge-base`（知识库）、`upgrade-multi-turn-memory`（多轮记忆）、
`upgrade-react-echarts`（前端图表）、`upgrade-sql-display`（SQL 展示）、
`persist-conversations`（会话持久化）、`result-polish`（结果打磨）、
`retail-rebrand`（业务改名）、`intent-guard`（写意图门禁）、
`eval-baseline`（v1 评测 26 条）、`eval-hard-set`（v2 难例 20 条）、
`harden-closeout`（加固收尾）、`init-version-control`（版本管理）、`add-readme`（说明文档）

### 阶段二：2026-12-09 · 换业务地基（4 个）

从"16 店超市"换成"万店零食连锁"：

`baseline-v2`（B0：八条铁律、SSE 分级、辖域与口径基线）、
`metric-info-fields`（B3：metric_info 扩到 12 列）、
`chain-knowledge-base`（M0-5：10 表 / 24 指标重建）、
`eval-chain`（13 条护栏基线）

### 阶段三：2026-12-10 · 语义与规范治理（4 个）

让系统能解析"华东/上周"，并把规范真正对齐：

`semantic-slots`（resolve_org + resolve_time，15 节点）、
`openspec-migration`（基线迁规格目录）、
`baseline-consistency`（eval 退出码、recall 异常隔离、5 条探针）、
`openspec-compliance`（9 份基线改写为 Requirement/Scenario，`archive` 可用）

### 阶段四：2026-12-11 ~ 12-31 · 工具治理与权限加固（63 个）

把"靠人"的地方变成"靠机器"：

`sql-static-guard`（M1a：AST 守卫 / LIMIT / 笛卡尔积 / 60s 超时）、
`doc-sync`（文档数字纳入探针）、
`retire-changelog`（退役已被工具替代的手工机制）、
`probe-hardening`（探针自检 + 覆盖率断言）、
`tenant-scope`（M1b-1：鉴权 + 行级辖域注入 + 越界拒绝）、
`scope-l1`（M1b-2：列级 + 指标级）、
`retire-status-markers`（清除基线手工状态标记）、
`session-ownership`（M1b-3：会话归属与 404 语义）、
`housekeeping`（文档与探针审计修复）、
`scope-property-tests`（权限性质测试：注入恒等 / 辖域封闭 / 敏感列）、
`fix-cli-params`（修正冒烟命令与 claim 参数）、
`grain-metadata`（粒度与唯一键声明，扇出检测接入 validate_sql）、
`gate-contract`（门禁契约：--runs N / 三轮≥2 / 移除容忍）、
`judge-normalize`（判据归一化：门店编号→名称、known_fail 复核期限）、
`eval-coverage`（评测集 18→29 条；修 6 处元数据与口径缺陷）、
`non-additive-guard`（不可加度量检测：grain.yaml 声明 + SUM 非主表检查）、
`absolute-time-parse`（日期字段写法模板：date_id/month_key/week_key 类型与示例）、
`eval-coverage-2`（评测集 29→37 条；新增 result_set 判据）、
`baseline-sync`（两份基线去数字：约束结构与字段，不约束条数与配比）、
`spec-traceability`（25 条需求验证器映射 + 5 处契约违约记录）、
`fix-refuse-passthrough`（inject_scope 放行 REFUSE 哨兵）、
`fix-contract-gaps`（CORS 环境分支、request_id 回写响应头、越权用例契约改口径）、
`fix-silent-termination`（心跳不杀任务 / 总超时 / 收尾补 error 帧）、
`fix-ranking-judge`（ranking 判据按类型定位列）、
`termination-frame-invariant`（sse-protocol 补终止帧不变式，L0）、
`analytics-period-compare`（周期对比：可比较性判定 + 对比窗口注入）、
`dimension-declaration`（维度声明：`conf/dimension.yaml` + 构建期校验）、
`analysis-contribution`（贡献度分解：`plan_analysis` 固定模板，不调用 LLM）、
`anomaly-threshold`（环比骤降：周粒度异常检测 + 阈值同源校验）、
`analysis-outlier`（跨店离群：组内 z 与百分位）、
`endpoint-test`（端点契约测试 8 条 + eval 改调 QueryService）、
`fix-permission-inconsistency`（权限判决两处不一致：public 恒放行 + 辖域缓存 TTL 60s）、
`access-plan`（列级判决收敛：AccessPlan 单点 + allowed 构造合一）、
`needs-mapping-tristate`（需求映射三态化：MAPPED / no_machine_check / UNMAPPED）、
`frontend-sse-test`（前端 vitest + SSE 契约 4 条：clarify 不再静默丢弃、newThread 补 abort）、
`doc-baseline-sync`（基线 10 处陈述对齐实现：7 份 delta + 1 处 Purpose 直改）、
`doc-contract-restore`（回滚 2 处「契约迁就实现」：恢复「应由元数据承载」+ 启用数改相对断言）、
`doc-fence-order`（四道防线顺序改为实际且更安全的次序：辖域注入移到 EXPLAIN 校验之前）、
`doc-drift-guard`（探针⑧ 过期断言黑名单 16 条 + 探针⑥ 扩至 14 组；零 delta，只改脚本与文档）、
`l0map-value-check`（探针③ 校验 L0_MAP 的值：`test_xxx(N)` 与 `N 条护栏`；零 delta）、
`eval-fail-triage`（评测 FAIL 自动重跑归因 `--retry-fail`：只提供证据不改判定；零 delta）、
`tristate-all-copies`（三态数 3 处副本同时校验并报行号；探针⑥ 输出副本处数；零 delta）、
`session-write-contract`（写入契约落地：断开不写空轮次 / clarify 落库 / 断开必审计；落库失败计数可见）、
`graph-traversal-test`（迁 `test_agent_mock` 进 `tests/` 守图拓扑：三路召回各断言一次 + 重试耗尽留 `state["error"]`；删零断言的 `test_agent_e2e`）、
`eval-gate-split`（门禁分层：Gate1 确定性 / Gate2 多数投票 + 全绿率；Gate1 失败分 HARD/SOFT 归因，避免把能力抖动报成安全漏洞）、
`result-invariants`（结果层不变量：占比自吞分母 / 零兜底，接进 execute_sql 与审计、评测透传；原三条，I2 全 NULL 实测 6/6 误报后删除——它标记的是正确答案）、
`metric-formula-to-agent`（结构化口径到达模型：payload 加 `formula` / `MetricInfoState` 透传 / prompt 渲染「口径：」行 + 天数警告；delta 按新增基线四问落在 `metric-governance`，未新开基线；对照实验证明 A、B 各自有效但都不充分）、
`strip-volatile-numbers`（删掉 prompt 里会漂的具体数字：`sales_per_sqm` description 删 71 字 / `customer_count`「约 100 倍」→「差一到两个数量级」/ prompt 第 6 条与告警常量去数字；零 delta）、
`metric-aware-table-protection`（`filter_table` 补 `{metric_columns}` + 确定性兜底 `apply_table_protection`：受保护表整表恢复、缺列补回；只改一节点内部，图仍 18 节点；零 delta。⚠️ 兜底在真实链路 23 轮零触发，生效的是 prompt）、
`pytest-collects-granularity`（`pytest_collects` 从「文件有测试」升级到「哪几条测试」：加两个可选字段 `min_tests: N` / `node_ids: [test_x | path::test_x]`，parametrize 展开算命中；零 delta，只改工具与映射。67 条映射里 18 条 `pytest_collects`，**12 条（66.7%）压在共享文件上**，已回填 5 条；7 条因 note 未点名函数名而未回填。反证：删掉一条测试，**BROKEN 只有 1 条**，改动前是 5 条全绿）、
`t1-semantic-slots-tests`（`semantic-slots` 两条需求的 Scenario 级验证：9 条 1:1 对应 9 个 Scenario + 3 条真实行为，12 条测试；fixture 是 `dw.dim_org` dump 的 45 行真实数据。delta 按真实行为重写「组织优先于门店」的正文——**门店从来不在候选集里**，原文暗示的「优先级比较」不存在。三态 UNMAPPED 8 → 6。⚠️ 标题改不动：openspec 2.2.0 禁止 Scenario 改名，见 roadmap/11）、
`eval-session-lifecycle`（评测工具自身的 session 缺陷：生命周期以**单条用例**为界、结束时显式 `await session.rollback()`；`dw_mysql_repository` 查询入口包 `try/except (PendingRollbackError, DBAPIError)` 尽力回滚后**原样抛出**、不静默重试。5 条测试 + 3 次缺陷注入，把 `eval-contract#工具可信性` 从 UNMAPPED 抬成 MAPPED）、
`llm-node-timeouts`（关键路径护栏：`get_llm` 加 `request_timeout=90` + **显式 `max_retries=0`**（不设则 SDK 默认重试 2 次，实测 5s 超时会被拖成 16.49s，换算到 90s 就冲破 180s 预算）；`filter_table` 单步 60s 超时 + 降级保留全部候选表；**降级轮退出判定分母**，全轮降级 → `passed=None` 而不是 PASS；C18/C40 从 `PERF` 改判 `ENV`。25 条测试 + 4 次缺陷注入）、
`eval-contract-capability-vs-gate`（能力报告三个断言分离：「两个口径都打印」/「`pass^k ≤ pass@k`」/「subset 运行」；「未测」定为独立状态并分 `partial`（部分轮降级，`pass@k` 计入 / `pass^k` 剔除）与 `full`（全轮降级，两者都剔除），JSON 拆 `untested_partial` / `untested_full` 两字段。`pass^3` 37/41 → **34/38**——比原来低，但它是诚实的）、
`capability-report-tests`（能力报告三个核心断言补测试：9 条 `tests/test_capability_report.py`，**每条附反证**（删 print / caret 分子改多数投票 / 不剔除未测 / subset 走 `_evaluate_gate` → 各自变红）；`spec_verifiers.yaml` 改 `pytest_collects` + `node_ids` 逐条点名 6 个节点；三态 48/25/5 → **49/24/5**、单测 387 → 396；同时以 `MODIFIED` 修基线正文两处过期陈述（分母不同 / 「pass^k 当前值（0）」去掉写死数字））、
`chat-storage-location-tests`（`conversation-storage#存储位置` 补 4 条测试 `tests/test_chat_storage_location.py`：ORM / 配置 / 接线 / 真库负向，**每条附反证**；`spec_verifiers.yaml` 改 `pytest_collects` + 4 个 `node_ids` 并诚实写清覆盖边界（不证明运行期绝无对 meta/dw 的会话写，那要 audit spy 未做）；三态 49/24/5 → **50/24/4**、单测 396 → 400）、
`retrieval-contract-tests`（`retrieval-contract` 3 条需求 UNMAPPED → MAPPED：融合规则 5 条 + 三路缺一不可 5 条（3 路 parametrize，collect 7 条）+ 三路召回参数 3 条，共 13 个 `def test_`（collect 15 条），纯假件不连 Qdrant/ES，**每条附反证**；`spec_verifiers.yaml` 三条改 `pytest_collects` + `node_ids` 逐条点名，note 写清边界（三路缺一不可只测「降级不静默」；三路召回参数为 partial——「改动须走变更规则 / 三轮评测」= Inspection 不在判据内）；`L0_MAP` 的「三路缺一不可」改指 `test_retrieval_contract(13)`；零 delta；三态 50/24/4 → **53/24/1**、单测 400 → 415）、
`script-exit-zero-check`（`check_evidence` 新增 check 类型 `script_exit_zero`：跑命令断言退出码 0（`cmd` 必填非空 `list[str]`、`cwd` 可选、`timeout_s` 默认 120、不走 shell；exit 0 → PASS，exit≠0/超时/找不到命令/非法配置 → BROKEN 带 exit code + 输出尾部截断）；新增单测 `tests/test_check_evidence_script_exit_zero.py` 15 条；`semantic-slots#节点契约一致` 由 `no_machine_check` 改 `script_exit_zero`（`cmd: [uv, run, python, app/scripts/check_graph_manifest.py]`，`cwd: data-lx-agent`，实测 exit 0）；零 delta；三态 53/24/1 → **54/23/1**、单测 415 → 430）
`frontend-contract-tests`（`conversation-storage#前端契约` 补 7 条前端测试：`frontend/src/lib/session.test.ts` 4 条 node 纯函数（`dwx_thread_id` 键 / 已有键不覆盖 / `setThreadId` / 幂等）+ `frontend/src/App.test.tsx` 3 条 jsdom Scenario（切会话先 `abort` 再写 `dwx_thread_id` 再 `fetch` 目标会话再 `restore`；`newThread` 同构）；装 `jsdom ^31.3.0` + `@testing-library/react ^16.3.3`（devDeps），`vite.config.ts` include 改 `src/**/*.test.{ts,tsx}`（全局 node，Scenario 用文件头 `// @vitest-environment jsdom` per-file）；登记 `script_exit_zero`（`cmd: [node, node_modules/vitest/vitest.mjs, run]`、`cwd: data-lx-agent/frontend`、`timeout_s: 180`；不用 `[npm, run, test]`：Windows 上 `npm` 是 `npm.cmd`，不带 shell 的 `subprocess.run` 实测抛 FileNotFoundError）；反证：删 `handleSelect` 的 `abort()` → App.test 红、改 `session.ts` 的 `KEY` → session.test 4 条全红；零 delta；三态 54/23/1 → **55/23/0**、UNMAPPED 归零；前端 vitest 11 passed（原 4 + 新 7），pytest 仍 430）
`l1-data-upgrade`（数据档位 L0 → L1：`--stores 300 --days 90 --orders-per-day 300 --end-date 20261208`，2026-09-10 ~ 12-08；**975 万单（9,747,652）/ 4,478 万行（44,784,840）**；285 营业 / 15 闭店；`dws_store_day` 25,650 行；造数 3,439 s（57m20s）；`manifest.json` sha256 `0f9a8b5b…e010`；知识库清空重建（`table_info` 10 / `column_info` 72 / `value_info` 358 / `metric_info` 24 / `column_metric` 45，`closure_rate` 改「L1 已有闭店数据；口径 / 评测未验收，暂不启用」）；全量评测 `--runs 3`（1h30m55s，结果落盘顶层加 `data_profile` / `data_version`）→ **pass@3 38/41（92.7%）· pass^3 32/40 · 未测 1（C11 partial）· flaky 5**，3 条失败归因为数据量变化非回归（C08/C33 明细月度聚合撞 60s 超时 3024；C26 坪效公式分母含 15 家闭店面积 101.39 vs gold 106.13），决策本轮不修；三态 55/23/0 与 pytest 435 不变）
`sales-per-sqm-denominator`（坪效 `sales_per_sqm` formula 分母：`(SELECT SUM(area_sqm) FROM dw.dim_store)` 含 15 家已闭店面积 40,890㎡ → 101.39（gold 只算本期有数据的 285 店 → 106.1291）；按「分母与分子同源」改为「本期有数据的门店」子查询 `(SELECT SUM(dw.dim_store.area_sqm) FROM dw.dim_store WHERE dw.dim_store.store_id IN (SELECT DISTINCT store_id FROM dw.dws_store_day WHERE date_id BETWEEN 本期起 AND 本期止))`（不写死 285），description 补「门店面积同样只算本期有数据的门店，不得用全表 SUM(area_sqm)（会把已闭店面积算进去）」；⚠️ 子查询首版用短别名 `s` 撞 `metric-governance#指标口径（formula）` 验证器（BROKEN 实际=1 期望=0）→ 改全限定列名解决，未改验证器；重建知识库（2m20s）→ C26 单独重测 **3/3**（`eval/results/20261231-093913.json`）；改 `conf/meta_config_chain.yaml` 仅 sales_per_sqm + 2 个测试夹具 + 文档；零 spec delta，三态 55/23/0/78 不变）
`l1-capability-probe`（L1 能力探测：`eval/cases_explore.yaml` 15 条 P01–P14 + P04b，**不进 42 条基线 / 不进 GATE / 不进 pass@k**；M3 无稳定选错表 → 触发条件未满足；M5 规模面触发（明细月度聚合 60s 超时 / KB 无 `dws_store_cate_day`）；dimension 层级触发（P09/M5-3 大区筛选空，`dimension.yaml` level=2 声明与实物不符）；`--runs 3` 那轮被 LLM 端点故障污染（r2 15/15 `Connection error.`，r1 多条 `Request timed out.`）→ 不作能力数字，有效轮 r0/r1 观察见 `openspec/changes/archive/2026-12-31-l1-capability-probe/report.md`）
`dimension-rollup`（dimension.yaml 大区/省区声明改 `rollup: {from_level: 4, to_level: 2|3, on: path_prefix}` 两跳上卷（旧 `dim_filter: {level: 2|3}` 因门店全挂 level=4 恒 0 行）→ 修【可切维度】段渲染（`_join_hint` 两跳上卷写法）；`store_join` 下沉 `_dim_params()` 读 `rollup.to_level` 不再硬编码 2/3；`load_dimensions` 加 rollup 合法性校验；`meta_config_chain.yaml:16` level 描述「1 总部到 5 门店」→「1 总部到 4 城市（无门店层）」并重建知识库；P09 `--runs 3` 3/3；M5-3 不再空但走 `fact_order_line` 仍 3024 超时（不属本变更）；回归 C28/C41/C42 3/3；记 fanout_guard 误拦一行；零 spec delta；pytest 435→439；三态 55/23/0/78 不变）

> **交叉校验**：16 + 4 + 4 + 63 = **87**，与 §二 标题的「87 个归档变更」
> 及 `openspec/changes/archive/` 的实际目录数一致（2026-12-31 实查 = 87）。
> ⚠️ 阶段四标题原写 50，实际正文列了 51 条（标题与正文差了 1，长期未被发现）；补齐新变更后统一为 58。

---

## 三、新人 30 分钟路径

1. `11-进度总览.md` —— 现在能做什么、不能做什么（5 分钟）
2. `openspec/project.md` —— 八条铁律（10 分钟）
3. `07-设计与评审机制.md` —— 怎么交付、怎么被验收（10 分钟）
4. `openspec/specs/` —— 10 份基线，按需查（5 分钟）

**不要先读 12-09 的现状评估**——它描述的是 2026-12-09，不是现在（原文已在 `11-进度总览.md` 附录 A，标注「当时」）。

---

## 四、关键数字（公开口径，只用于规模合理性校验）

| 项 | 数值 | 来源 |
|---|---|---|
| 门店数 | 21,948 家（2025 年末，零食很忙 + 赵一鸣） | 公司 2025 年度业绩公告 |
| GMV | 935.69 亿元（2025） | 同上 |
| 覆盖 | 30 个省，约 60% 门店在县乡 | 同上 |
| 单店日均单量 | 452 单 | 券商研报（2024） |
| 单店日均 GMV | ≈ 1.55 万元 | 券商研报（2024） |
| 客单价 | ≈ 35 元 | 券商研报（2024） |
| 单店年营收 | ≈ 567 万元 | 券商研报（2024） |
| 150㎡ 标准店 | 月销 45–60 万，毛利 18–22% | 行业公开调研 |

> 以上均为**公开口径**，只用于规模测算与场景合理性校验，不代表任何企业内部真实数据。
> 简历上一律表述为「以公开经营数据为参照做的原型」，**不要写成「服务过零食很忙」**。

---

## 五、本项目的真实规模（与上表区分）

模拟数据，非公开口径：

| 项 | 数值 |
|---|---|
| 组织 | HQ 1 / 大区 5 / 省区 15 / 城市 25 / 门店 300 |
| 数据 | 14 张链式表；975 万单 / 4,478 万行（L1：300 店 × 90 天 × 300 单，2026-09-10 ~ 12-08；285 营业 / 15 闭店） |
| 指标 | 24 个（17 启用） |
| 节点 | 18 个 |
| 评测 | 42 条护栏 41/41 |

> 41/41 不含 C13：它是 known_fail（生成侧偶尔写
> `JOIN dim_date ON month_key` 触发扇出被守卫拦下），
> 报告单独记录、不进分母、不影响退出码。
> **L1 换数后（2026-12-30，`eval/results/20261230-220814.json`，顶层 `data_profile=L1`）**
> 3 条失败均属数据量变化、非回退：C08 / C33 的 gold_sql 在 `fact_order_line`
> 单月 1,630 万行上全扫、撞 60s `max_execution_time`（3024）；C26 坪效公式分母
> `SUM(area_sqm)` 含 15 家已闭店门店面积（公式 101.39 vs gold 106.13）→ **已由
> `sales-per-sqm-denominator` 修复**（分母改「本期有数据的门店」同源子查询；
> 重建知识库后 C26 单独重测 **3/3**，`eval/results/20261231-093913.json`）。
> **2026-12-31 全量重跑 `--runs 3`（1h18m59s，`eval/results/20261231-110951.json`）**：**pass@3 41/41（100%）· pass^3 34/41 · 未测 0 · flaky 7**；3 条失败全部消除（C26 3/3；C08/C33 本次也 3/3，未再撞 60s 超时，时点现象）。
> 各轮通过 r0 37/41 · r1 40/41 · r2 39/41，各轮环境故障 3/1/0（Connection error 等）；flaky 7 条（C02/C06/C09/C24/C25/C30/C38 均 2/3；按多轮多数判 PASS 计入分子）。