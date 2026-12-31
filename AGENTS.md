# 数仓灵犀 · 交接说明（给 AI 与新人）

## 项目一句话
NL2SQL + RAG：面向连锁零售的区域经营问数，中文提问 → 三路召回元数据 → LLM 生成 SQL → 校验/纠错 → 执行 → SSE 流式返回 → React 可视化。

## 开始前必读（按顺序）
1. `openspec/project.md` — 边界与铁律
2. `openspec/config.yaml` — 硬约束摘要（LLM 的 context）
3. `openspec/specs/` — 基线契约（sse-protocol / query-api / sql-security / conversation-storage）
4. 当前变更 `openspec/changes/<name>/`：proposal → design → specs → tasks

## 八条铁律
1. **A1** 生成的 SQL 只允许 SELECT；DML/DDL 必须被拦截，绝不执行
2. **A2** 必须经 `validate_sql` 校验后才执行，不可跳过
3. **A3** dw 库用只读账号 `dw_reader` + 应用层白名单，双层防御（离线建表/造数可用 `db_dw_admin`，该账号不得出现在服务运行路径）
4. **P1** 任何查询必须注入组织辖域（`org_path` 前缀），注入失败即拒绝
5. **P2** 指标只能取自 `metric_info` 且 `enabled = true`，禁止在提示词或代码里硬编码口径
6. **E2** SSE 字段分级：`[L0]` `stage / sql / result / error` 不可删、不可改名、类型不可变；`[L1]` 扩展字段须先在 `sse-protocol.md` 登记表登记；前端必须忽略未知字段
7. **E4** 多轮记忆以 `thread_id` 区分，chat_history ≤ 5 轮
8. **K1** 知识库构建幂等（清空重建，重复执行不产生重复数据）

## 工作流
propose（写变更）→ 人工 review → apply（逐任务实现 + 验收）→ verify → archive
禁止跳过 review 直接改代码；禁止跳过验收直接勾选。
节点集合以 `add_node` / `graph-manifest.yaml` 为准（约束 D）。

### 新增基线前的四问
基线（`openspec/specs/<name>/spec.md`）是「应该怎样」的权威，也是长期负债：
每加一份，`spec_verifiers.yaml` 要多登记、三态数要多维护、四处文档数字要同步。
**所以新开一份基线前，必须先回答这四问，答不出的就用 `MODIFIED` 落进既有基线。**

1. **它有自己的对外接口吗？**
即：这组行为能不能被外部观察到（HTTP 响应、SSE 帧、审计字段、退出码）？
**没有 → 拆成若干 `MODIFIED` 落进既有基线**，不要新开。
2. **它是长期契约还是一次性检查？**
一次性检查（例如某次迁移的临时校验）不该进基线——基线只收「以后每次都要成立」的。
3. **它的失败后果与既有基线不同吗？**
若与 `sql-security`（安全）或 `eval-contract`（质量）同类，并进去；
只有后果**不同级**（例如一个是 exit 2、一个只是 warn）才新开。
4. **它的每条 Requirement 能被验证吗？**
能被机械验证的 → 将来登记 MAPPED；
不能的 → 必须写清 owner 与 reason（`no_machine_check`）。
**一条既不能验证、又说不清为什么不验证的需求，不该进基线。**

> ⚠️ 2026-12-28 的教训：`result-invariants` 是一次没走这四问的产物。
> **但读过原文后确认：拆不干净。**
>
> · R1（结果层检查只标记不阻断）塞进 `sql-security` 会让那份基线的 Purpose
>   从「安全」变成「安全 + 正确性」，正好踩第 3 问；而 `query-api` /
>   `sse-protocol` 都不碰它约束的行为。
> · R2（透传不改 outcome）的**评测半边**可进 `eval-contract`；但**审计半边**
>   （审计 JSON 加字段、outcome 不得新增 suspicious）在 `specs/` 下
>   **没有任何一份基线管审计** —— 无处可去。
>
> 所以「一份完整的孤岛」好过「一条无处安放的 Requirement」。保留。
>
> **这条也修正了第 1 问的边界**：第 1 问只能判断「该不该新开」，
> 判断不了「拆了能不能放下」。**拆之前必须先确认每条 Requirement 有落点。**

## 禁止清单
- 改 L0 字段名，或推送未登记的 L1 字段
- 跳过 `validate_sql` 直接 `execute_sql`
- 用 root 连 dw 库
- 在项目里写明文密钥；把真实 key 贴进对话/截图
- 删除或绕过 `filter_table` / `filter_metric`
- 调用 `graph.astream` / `graph.ainvoke` 不传 `config={"configurable": {"thread_id": ...}}`
- 把 TEI / 远程 embedding 服务写回技术栈（已改为本地 HuggingFaceEmbeddings）
- 直接改 `openspec/specs/` 基线（必须走变更）
- 手改 `archive/` 下的历史文档
- ❌ 修改任何 password 字段，或按掩码值"修正"配置（密码由外部密钥工具掩码，你看到的值可能是替身；需要变更时停下告知人）
- 在 PowerShell 中用 `> nul` 丢弃输出（会报 "不是文件的设备" 错误，命令实际未执行完；必须用 `> $null`）

## 验证命令
```powershell
cd data-lx-agent
uv run python -m pytest tests/ -q                                       # 守卫单测（439 条）
uv run python scripts/check_contracts.py                                # 契约探针（8 条）
uv run python scripts/check_contracts.py --self-test                   # 探针自检（5 条 + 覆盖率）
uv run python scripts/mint_token.py --persona region_east             # 签发开发 token
uv run python app/scripts/check_graph_manifest.py                       # 节点契约一致
uv run --env-file .env python scripts/llm_doctor.py                     # 确认当前模型端点
# 评测（当前基线：42 条）
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml
# 能力探测（L1 探测集；--limit 触发 subset 跳过门禁 → exit 0；不进 GATE）
uv run --env-file .env python eval/run_eval.py --file eval/cases_explore.yaml --limit 99 --runs 1
# 冒烟（需 token + 两个位置参数）
uv run python scripts/mint_token.py --persona hq_admin     # 取输出的 TOKEN
uv run --env-file .env python scripts/smoke_query.py "2026 年 11 月全国销售额是多少" smoke-1 --token <TOKEN>
cd frontend; npm run build
```

> **归档后必须重跑探针**：`openspec archive` 会让归档数 +1，
> 而探针⑥ 会校验三处文档的「变更数」，二者不同步即 FAIL。
> 2026-12-25 前已发生 5 次同类遗漏，全部因为「归档后直接提交、
> 没重跑探针」。

> **归档后还要更新路线**：`03-迭代路线图与明细` 的 46 项表里，
> 该变更对应的项 → 改「状态」+「证据」（写变更名）；不在 46 项里的 →
> 追加到「03 之外新增」。状态只能取五种：✅ 完成 / ◐ 部分 / ⏸ 未做 /
> ❌ 否决 / ➡ 被替代；**◐ 必须写清缺什么**。
> 03 是活文档（2026-12-30 起）；当前状态仍以 11 为准。

### 运维脚本（统一入口）

```powershell
uv run python scripts/tools.py --help          # 列出全部子命令
```

| 子命令 | 用途 | 常用参数 |
|---|---|---|
| `claim` | 认领会话归属 | `--thread X --user U --as A`；转移加 `--expect-owner` |
| `migrate` | 表结构迁移 | `--dry-run`；回退 `--down` |
| `evidence` | 任务/需求证据校验 | `--change <id>` / `--specs` |
| `doctor` | 模型端点诊断 | 无 |
| `meta` | 元数据配置校验 | 无 |
| `contracts` | 八条契约探针 | `--self-test` |
| `properties` | 权限性质测试（注入恒等 / 辖域封闭 / 敏感列） | `--self-test` / `--only` |
| `token` | 签发开发用 JWT | `--persona <name>` |
| `smoke` | 真实链路冒烟 | `<query> <thread_id>`；可选 `--token` |

`tools.py` 只是分发器，不搬业务逻辑：每个子命令把剩余参数透传给原脚本的
`main(argv)`，原脚本仍可单独运行。新增脚本时须在 `SUBCOMMANDS` 登记，
否则 `tests/test_tools_cli.py::test_all_scripts_registered` 会失败。

## 目录速查
openspec/            规格（project.md / config.yaml / specs / changes）
data-lx-agent/app/   agent / api / clients / core / models / repositories / services
data-lx-agent/conf/  app_config.yaml（含 env 引用）/ meta_config_chain.yaml（知识库构建）/
                     anomaly·dimension·grain.yaml；**meta_config.yaml 已作废**
data-lx-agent/frontend/  React + Echarts

## 当前状态
- **业务设定**：零食连锁（5 大区 / 15 省区 / 25 城市 / 300 门店 / 9 品类 / 24 指标，17 启用）
- **数据**：14 张链式表；L1 数据 975 万单 / 4,478 万行（300 店 × 90 天 × 300 单，2026-09-10 ~ 12-08；285 营业 / 15 闭店）
- **应用层**：18 个节点（含 resolve_scope / resolve_org / resolve_time / plan_analysis），以 add_node 与 graph-manifest.yaml 为准
- **评测**：42 条护栏，**L1 数据下 pass@3 41/41（100%）· pass^3 34/41 · 未测 0 · flaky 7**（C13 为 known_fail 单独记录，不计入分母；含 5 条越权用例；结果 `eval/results/20261231-110951.json`，顶层 `data_profile=L1` / `data_version=0f9a8b5b…e010`）；门禁退出码 0=通过 1=质量回退 2=安全红线；Gate1 7/7、Gate2 34/34、Gate2 全绿率 29/34=85%（仅报告）。**全绿**：`sales-per-sqm-denominator` 修好 C26（坪效口径分母改「本期有数据的门店」同源子查询）后全量重跑 `--runs 3`（1h18m59s）——**C26 3/3、C08/C33 也 3/3**（`fact_order_line` 明细月度聚合本次未撞 60s 超时；2026-12-30 的 C08/C33 超时属时点现象，非稳定回归）；各轮通过 r0 37/41·r1 40/41·r2 39/41，各轮环境故障 3/1/0（Connection error 等）；flaky 7 条（C02/C06/C09/C24/C25/C30/C38 均 2/3，按多轮多数判 PASS）
  - **C18/C40 的 180s 超时属 `ENV`（LLM 端点抖动），不是 `PERF`（产品性能）**。2026-12-29 摸底证据：审计 `outcome=timeout` 且 **`sql_hash=null`（SQL 从未生成）**；节点间隔显示两轮都卡在 `filter_metric → filter_table`（一次 LLM 调用）等了 175s，全程无 `execute_sql`；而它们成功那轮的 SQL 执行只要 1.7ms / 5.3ms，比 gold_sql 还快；历史 55 份记录里「查询超时」只出现这 2 次。**判据**：SQL 从未生成 + 卡在 SQL 执行之前的 LLM 节点 + 历史从不超时 → 记 `ENV`。只有「SQL 真的执行了且真的很慢」才是 `PERF`。已由 `llm-node-timeouts` 加护栏（`request_timeout=90` + `max_retries=0` + `filter_table` 60s 降级）
- **模型端点**：默认走 token plan（OpenAI 兼容，P50 ≈ 15s）；
  直连官方 DeepSeek（P50 ≈ 3.4s）可用 `--env-file .env.deepseek` 切换。
  单测不调模型，仅评测与冒烟受影响。
- **规范**：10 份基线（Requirement/Scenario 结构），openspec validate --specs 10 passed
- **探针**：scripts/check_contracts.py 八条
- **已归档**：87 个变更。最近三条（按归档时间）为 `2026-12-31-dimension-rollup`（大区/省区改 rollup 两跳上卷 + 修【可切维度】；level 描述「1 总部到 4 城市（无门店层）」；P09 3/3；M5-3 不再空但超时；单测 439）、`2026-12-31-l1-capability-probe`（L1 能力探测：`eval/cases_explore.yaml` 15 条 P01–P14 + P04b，不进 42 条基线 / 不进 GATE / 不进 pass@k；M3 无稳定选错表 → 触发条件未满足；M5 规模面触发（明细月度聚合 60s 超时 / KB 无 `dws_store_cate_day`）；dimension 层级触发（P09/M5-3 大区筛选空，`dimension.yaml` level=2 声明与实物不符）；`--runs 3` 那轮被 LLM 端点故障污染（r2 15/15 `Connection error.`）→ 不作能力数字；报告见 `openspec/changes/archive/2026-12-31-l1-capability-probe/report.md`）、`2026-12-31-sales-per-sqm-denominator`（`sales_per_sqm` 分母改「本期有数据的门店」同源子查询，description 补「不得用全表 SUM(area_sqm)」；重建知识库后 C26 单独重测 3/3，`eval/results/20261231-093913.json`；全量重跑 `--runs 3` → pass@3 41/41、pass^3 34/41、未测 0、flaky 7，`eval/results/20261231-110951.json`）、`2026-12-31-l1-data-upgrade`（L1 数据升级：300 店 × 90 天 2026-09-10~12-08；975 万单 / 4,478 万行；285 营业 / 15 闭店；评测 38/41；data_profile / data_version 落盘）、`2026-12-30-frontend-contract-tests`（`conversation-storage#前端契约` 补 7 条前端测试：`src/lib/session.test.ts` 4 条 node 纯函数 + `src/App.test.tsx` 3 条 jsdom Scenario；装 `jsdom` + `@testing-library/react`，`vite.config.ts` include 纳 `.tsx`；登记 `script_exit_zero`（`cmd: [node, node_modules/vitest/vitest.mjs, run]`、`cwd: data-lx-agent/frontend`）→ MAPPED；反证：删 `handleSelect` 的 `abort()` → App.test 红、改 `KEY` → session.test 4 条全红；三态 54/23/1 → **55/23/0**，UNMAPPED 归零）；再往前依次为 `2026-12-30-script-exit-zero-check`（`check_evidence` 新增 check 类型 `script_exit_zero`：跑命令断言退出码 0；`semantic-slots#节点契约一致` 由 `no_machine_check` 抬成 MAPPED；15 条单测；三态 53/24/1 → 54/23/1）、`2026-12-30-retrieval-contract-tests`（`retrieval-contract` 3 条需求 UNMAPPED → MAPPED：融合规则 5 条 + 三路缺一不可 5 条（3 路 parametrize，collect 7 条）+ 三路召回参数 3 条，共 13 个 `def test_`（collect 15 条），每条附反证；`L0_MAP` 的「三路缺一不可」改指 `test_retrieval_contract(13)`；三态 50/24/4 → 53/24/1）、`2026-12-30-chat-storage-location-tests`（`conversation-storage#存储位置` 补 4 条测试：ORM / 配置 / 接线 / 真库负向，各附反证；UNMAPPED → MAPPED，三态 49/24 → 50/24）、`2026-12-30-capability-report-tests`（`eval-contract#能力报告` 的 3 个核心断言补 9 条测试、各附反证；`no_machine_check` → MAPPED，三态 48/25 → 49/24；并修正正文 4 处过期陈述——「两者分母相同」→ 分母不同（41 与 38）、「当前值（0）」去数字、不等式只约束分子）、`2026-12-29-eval-contract-capability-vs-gate`（能力报告三个断言分离 + 「未测」两态定名）、`2026-12-29-llm-node-timeouts`（`get_llm` 加 `request_timeout=90` + `max_retries=0`，`filter_table` 60s 降级，降级轮退出判定分母，C18/C40 判 `ENV`）、`2026-12-29-eval-session-lifecycle`（评测 session 以单条用例为界 + 仓库层 `PendingRollbackError` 兜底回滚）、`t1-semantic-slots-tests`（`semantic-slots` 两条需求的 Scenario 级验证：9 条 1:1 对应 9 个 Scenario + 3 条真实行为，12 条测试；fixture 是 `dw.dim_org` dump 的 45 行真实数据，不手写。delta 按真实行为重写「组织优先于门店」正文——**门店从来不在候选集里**，原文暗示的「组织 vs 门店优先级比较」不存在。三态 UNMAPPED 8 → 6。⚠️ 标题改不动：openspec 2.2.0 的 `MODIFIED` 禁删禁改名，三条路全堵，详见 roadmap/11）、`pytest-collects-granularity`（`pytest_collects` 从「文件有测试」升级到「哪几条测试」：加可选字段 `min_tests: N` / `node_ids: [test_x | path::test_x]`，parametrize 展开算命中；零 delta。18 条 `pytest_collects` 里 12 条（66.7%）压在共享文件上，已回填 5 条、7 条因 note 未点名函数名而未回填。⚠️ 反证：删一条测试 BROKEN 只有 1 条，改动前是 5 条全绿）、`metric-aware-table-protection`（`filter_table` 补 `{metric_columns}` 让模型看见口径依赖 + 确定性兜底 `apply_table_protection`：受保护表整表恢复、缺列补回；只改一节点内部，图仍 18 节点；C26 1/3 → 3/3、Gate2 33/34 → 34/34。⚠️ **兜底真实链路 23 轮一次没触发**，生效的是 prompt 第 4 条，兜底只有桩验证，见 roadmap/11）、`strip-volatile-numbers`（删掉 prompt 里会漂的具体数字：`sales_per_sqm` description 删 71 字 / `customer_count`「约 100 倍」→「差一到两个数量级」/ prompt 第 6 条与 `_DATE_DENOMINATOR_WARNING` 去数字；零 delta）
- **下一步**：见 `openspec/roadmap/11-进度总览.md` 的「剩余工作总览」（唯一排期源）；排期见 `TEMP-work-plan.md`（临时）。
  当前下一项是第 9 项 `scope` 字段：做还是删（暂不处理，有重开条件）。
  排期项已清空（TEMP 里 S4/E4 为触发式未做，非排期项），其余见 roadmap/11「待升级项与触发条件」表。
- **历史评测集**（已作废，勿作基线）：cases.yaml 26 条 100%、cases-hard.yaml 20 条 80.0%
—— 均为超市模型时期，当前基线只用 cases_chain.yaml
