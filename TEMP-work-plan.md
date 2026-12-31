# 剩余工作清单（临时）

> ⚠️ **本文件是一次性排期清单，全部勾选后删除。**
> 生成时间：2026-12-25
> **它只排「现在该做什么」，不复制待升级项的全文**——那 **68 条**各有触发条件，
> 唯一来源是 `roadmap/11` 的「待升级项与触发条件」表。抄过来必漂。

> **完成一项立刻打勾并写 hash，不要攒到一轮结束。**
> 2026-12-25 就攒了 4 项没勾（S1/S2/S3/T2 全部完成、归档、提交了，
> 复选框还是 `[ ]`）——**这份清单的目的是「防止忘记」，而它自己忘了。**
> 这与当天所有漂移同源：动作做了，记录没跟上。

> **复选框图例**：`[ ]` 未开始 / `[x]` 已完成并归档 / `[~]` 代码完成但受阻未归档
> / `[-]` 已取消（摸底后判定不做，**必须写明为什么取消**）
> （`[~]` 必须在这一条里写明**被什么阻塞**，否则下一个人看不出它卡在哪）

> **「项」与「变更」不是一回事**：一项可以是变更（有 `openspec/changes/<name>/`
> 目录、走过 propose→apply→verify→archive），也可以不是（例如摸底后被否决的 E3——
> 它没有目录、没归档，但仍是清单里的一项，用 `[-]` 标记取消）。

## 一、三类工作的关系

| 层 | 内容 | 数量 | 现在的状态 |
|---|---|---|---|
| ① 排期表 | `roadmap/11` 剩余工作总览 | 1（第 9 项） | 空（第 9 项暂不处理） |
| ② 实现层的边界与债 | 待升级项表 | **68** 条有效（78 数据行 − 10 条已关闭：6 条整条划掉（含 `check_evidence` 缺 `script_exit_zero`、`sales_per_sqm` 坪效口径）+ `L0_MAP` 已修复 + `dimension.yaml` 大区/省区声明已修复（dimension-rollup）+ `llm-node-timeouts` 已处理 + B 档「需求映射 B 档 8 条」已清零；12-31 新增 fanout 误拦行） | **3 条触发已满足**，其余等条件 |
| ③ 能力层缺口 | M3 检索 / M5 OLAP | 2 项 | 均 0%，代码全仓零命中，触发条件未满足 |

**② 和 ③ 的区别**：② 是「现在够用，只是边界清楚」；③ 是「现在没有」。
所以 ② 的每条写「什么情况下必须改」，③ 的每项写「什么情况下才需要」。

## 阶段一 · 补机制（6 项：S1-S6，其中 S4 不启动）

- [x] **S1 · `L0_MAP` 的验证器说明自动校验** —— 半天 ✅ 568b22d
  - 依据：已观测 **3 次**（12-14 表里写「待实现」；12-18「eval 13 条复算」过期两代；
    12-25 今天发现 `check_contracts.py:48` 写「13 条护栏」而实际 42 条）
  - 修法：探针③ 加两条——
    ① 解析 `test_xxx(N)` 的 N，与 `tests/` 下实际 `^def test_` 计数比对
    ② 解析 `N 条护栏`，与 `eval/cases_chain.yaml` 的用例数比对
  - 不动：`app/` 零改动，只改 `check_contracts.py`
  - 验收：反证——把 `test_auth(7)` 改成 `(8)` → 必须 FAIL

- [x] **S2 · 评测 FAIL 自动对拍** —— 1 天 ✅ 5a7f5e5
  - 依据：已发生 **4 次**（C44 兜固定模板、模型自写 `CAST(gmv AS DECIMAL)` 截断小数
    致 0.26 偏差…），每次都要人手判断「这是真回归还是 LLM 写歪了」
  - 修法：全量评测 FAIL 时，自动重跑该用例一次并对比两次的 SQL 与结果，
    给出「SQL 相同→可能是数据/环境」「SQL 不同→LLM 随机」的判定
  - 验收：用一个已知 flaky 用例（C44）连跑 3 次，对拍结论与人工判断一致

- [x] **S3 · 状态表由脚本派生（或去掉数字）** —— 中 ✅ 2af1258（改为「三态 3 处副本同时校验」，实际范围比原设小）
  - 依据：已发生 **4 次**（12-11 抬头、12-24 通读发现 16 处、12-25 又 8 处）
  - 修法二选一：
    (a) `roadmap/11` 的三态数改由 `check_evidence --specs` 生成
    (b) 文档里不写数，只写「见 `check_evidence --specs` 输出」
  - 验收：改完 grep「39 / 22」应只在脚本输出里出现，文档里 0 处
  - ⚠️ 这一项成本最高，可以放最后做；S1/S2 做完后它可能已不痛

## 阶段一补充 · 由 S1-S3 繁衍出的新问题

- [x] **S5 · 写下「探针工具自身结构」的决定** —— 30 分钟 ✅ 41093d0

**为什么是新出现的**：S1/S2/S3 各修一个具体问题，加起来给
`check_contracts.py` 加了 445 行（1276 → 1721）。每一笔都是对的，
但没有一笔是「这个工具本身该怎么长大」。12-25 评估过是否拆包，结论不拆——
**而如果这个结论不写下来，下一个人会重新论证一遍。**

**动作**：① `check_contracts.py` 文件头加「为什么是一个文件」一节
② `roadmap/11` 待升级项加一条，带同样的触发条件

**零代码逻辑改动**，八条探针不受影响

**验收**：两处 diff + 八条探针 PASS（证明加注释没碰逻辑）

- [ ] **S4 · `check_graph_manifest` 校验 reads/writes** —— 中
  - 依据：已发生 **2 次**（`generate_sql` 声明读 `time_range` 实际不读；
    `add_extra_context` 新增读 `metric_infos`/`table_infos` 靠人工发现）
  - ⚠️ **触发条件是「第 3 次」——还没到。本项先不启动，等第 3 次出现**

- [x] **S6 · 归档后自动重跑探针** —— 20 分钟 ✅ aa706b2

**为什么是新出现的**：T2 归档后直接提交，导致 66 vs 67 不一致，
而探针⑥ 正是在归档**前**跑的、当时是绿的。

**动作**：在 `AGENTS.md` 的归档流程里写明「archive → 重跑探针 → 修文档 → commit」，
这一步已由上面「二」完成；本项只是打勾确认。

**触发条件（若将来频繁忘）**：考虑把「归档后重跑探针」做成 `tools.py` 的一个
子命令（如 `tools.py archive <name>`），自动串起 archive + 探针。

## 阶段二 · 补明确欠账（3 项）

- [x] **T1 · 需求映射 B 档 8 条** —— 3.5 天 ✅ t1-semantic-slots-tests（归档 2026-12-29）
  - 内容：`detect_org` 与 `parse_time` 是纯函数、9 个 Scenario 无一条实测
    （⚠️ 原写 `detect_time` 系笔误；原写「零单测」也不准确，见 roadmap/11:175 更正）
  - 为什么算欠账：不是「等业务」，是「有需求、有实现、无验证」
  - 验收：`check_evidence --specs` 的 UNMAPPED 从 8 → 0
  - **实际只做了 8 条里的 3 条**（12 条测试 + 1 条 `no_machine_check`）。
    原估 3.5 天里，前端契约 1 天 + 三路召回 1 天 + 其余 0.5 天仍在；⚠️ 其中「前端契约 1 天」旧口径（要建前端测试框架）已过时——2026-12-30 核实框架已有（vitest ^5.1.2），三项已于 12-30 补齐（`frontend-contract-tests`）；`npm run test` 现 11 passed
    （那 5 条不在本变更范围）。**三态 8 → 5，当时剩 5 条 UNMAPPED：**
    ~~`conversation-storage#存储位置`~~ ✅ 12-30 补 4 条测试登记 MAPPED
    （`chat-storage-location-tests`，四层判据）；
    ~~`retrieval-contract#三路召回参数` / `#三路缺一不可` / `#融合规则`~~ ✅ 12-30
    补 13 条行为级测试登记 MAPPED（`retrieval-contract-tests`，A/B/C 三组，
    纯假件，逐条附反证）/ ~~`#前端契约`~~ ✅ 12-30 补前端测试登记 MAPPED（`frontend-contract-tests`）。
    ✅ `semantic-slots#节点契约一致`：2026-12-29 记 `no_machine_check`（口径失真），
    **2026-12-30 已由 `script-exit-zero-check` 抬成 MAPPED**——`check_evidence` 新增
    `script_exit_zero`（跑命令断言退出码 0），spec_verifiers 改
    `cmd: [uv, run, python, app/scripts/check_graph_manifest.py]` + `cwd: data-lx-agent`（实测 exit 0）。
    三态 53/24/1 → **54/23/1**，单测 415 → 430。
    ✅ `conversation-storage#前端契约`：2026-12-30 由 `frontend-contract-tests` 补测
    （`frontend/src/lib/session.test.ts` 4 条 node + `frontend/src/App.test.tsx` 3 条 jsdom Scenario），
    登记 `script_exit_zero`（`cmd: [node, node_modules/vitest/vitest.mjs, run]`、`cwd: data-lx-agent/frontend`），
    三态 54/23/1 → **55/23/0**（UNMAPPED 归零；前端测试 11 passed，pytest 仍 430）。

- [x] **T2 · 会话写入契约三件套** —— 1 天 ✅ 6cce5b1
  （含 T2b「落库失败可见」，同一变更内完成）
  - 内容：① 写入契约未实现（异常分支照常落库）
    ② 客户端断连不落库不审计
    ③ `clarify` 帧不落库（刷新后反问丢失，要加 `clarify_json` 列 + 迁移）
  - 为什么一起做：三者是同一个函数 `_persist_turn` 的三个缺口
  - 验收：一条端到端测试「断连 → 不落库」「反问 → 落库 → 刷新后仍在」

- [x] **T3 · 根目录脚本失效（`test_agent_mock` / `test_agent_e2e`）** —— 半天 ✅ graph-traversal-test（归档 2026-12-28 `e238db4`）
  **已归档**（原「被 E1 阻塞」已由 E1 解除）

  **已完成的内容**：
  · 新建 `tests/test_graph_traversal.py`（360 行，2 条测试）
  · 删除 `test_agent_mock.py`（222 行）与 `test_agent_e2e.py`（124 行）
  · 连带改 3 处：`README.md:100` 目录树、`06-落地执行清单.md:92` 验收命令、
    `tests/test_access_plan.py:73` 的 docstring
  · 265 passed · 探针 8/8 · 反证对照表成立

  **为什么当初没归档**：归档前全量评测 40/41，失败的 C02 **不在** `AGENTS.md`
  记录的 flaky 名单（C31/C35/C39/C06/C44）内，按「评测未通过不许强行归档」
  停下。C02 的根因与 T3 无关（详见「阶段二点五」）。
  **阻塞已于 2026-12-28 由 E1（`eval-gate-split`）解除**——E1 把门禁拆成两档、
  给 C02 这类用例一个「按能力判、多数投票」的归属，重跑 41/41 后归档。

  **T3 顺带挖出的盲区（比 T3 本身重要）**：
  · 全仓**没有任何测试真的跑 `graph.astream`**
  · `decide_next_node`（validate→execute/correct/END 的核心路由）**零覆盖**
  · `check_graph_manifest` 只比对 `add_node` 名单，**不校验边**
  → 图的边连错了，263 条单测全绿、8 条探针 PASS、42 条评测也可能过
    （只要模型凑巧给出 SQL）。这个盲区从 `check_graph_manifest` 建立那天
    一直存在。
  → 已由新测试补上，并有对照表为证：删 `add_edge("extract_keywords",
    "recall_metric")` → 新测试红，其余 263 条单测与 8 条探针全绿。

  **一处按字面要求会做错的地方（留档）**：
  原要求「retry 到 3 次后出现 error 帧」。实测**图本身不推 error 帧**
  （流里 error 帧数 = 0）——`validate_sql` 只写 `state["error"]`，
  补帧是 `QueryService.query` 收尾的责任，已由
  `tests/test_silent_termination.py::test_retry_exhausted_emits_error_frame` 覆盖。
  故断言落在「`state["error"]` 非空，服务层才有东西可补」，而非「图推 error 帧」。
  按字面写会把服务层的契约错记到图层。

  - 内容：`_make_state` 只给 14 个字段、无 identity，`resolve_scope` 直接 `fatal_error`
  - 为什么算欠账：`pyproject.toml:37` 是 `testpaths = ["tests"]`，这两个脚本在
    `data-lx-agent/` 根目录，**pytest 根本收不到**（实测 `--collect-only` 248 条、脚本 0 条）。
    探针也不跑 → **失败且沉默**
  - ⚠️ **不是完全无人看管**：`tests/test_access_plan.py:69` 的
    `test_fallback_matches_direct_computation` 就是为这两个脚本写的，
    用与节点相同的表达式钉住了「`access_plan` 为 None 时的回退分支」。
    所以已守的是**那一条假设**，没守的是「脚本本身还能不能跑完」
  - ⚠️ **不止一个脚本**：`test_agent_mock.py` 与 `test_agent_e2e.py` 同在根目录，
    且两者的 `_make_state` **逐字相同**（都只有 14 个字段、都无 `identity`），
    所以同一个原因让两个都失效。只修一个会留下另一半。
    差别在失效方式：mock 版零依赖、立刻炸；e2e 版还要先起 MySQL/Qdrant/ES，
    起不来就连不到那一步——**后者的沉默更彻底**
  - 验收：两个脚本都能跑通；或明确删除并在 `AGENTS.md` 写明「已弃用」
    （删的时候要连带处理 `test_access_plan.py:69` 那条测试的 docstring 引用）

## 阶段二点五 · 评测与指标口径（2026-12-28 繁衍）

**一句话**：T3 归档前跑评测 40/41，C02 不在 flaky 名单、单跑 1/3。
查下来不是端点漂移，是**模型不遵守指标口径**的系统性错误。

**三条证据**：端点 0.68s 健康且同一进程相邻三次输出分裂（非漂移）；
三次失败 SQL 逐字同源（非随机）；错法是众数 2/3（**多轮投票会锁定错误**）。

**根因三层**

① **指标口径与问句形态必然冲突**
· `conf/meta_config_chain.yaml:211` 的 `category_share` 的**口径原文**是
`SUM(fact_order_line.amount)/SUM(SUM(fact_order_line.amount)) OVER ()（按 category_l1 分组）`
—— 这个口径**返回全部分组**，不是单组占比
· C02 只问「膨化」一个品类 → 模型为满足「只返回一行」，把过滤推到外层 `WHERE`
· MySQL 执行顺序是 `WHERE` → 窗口函数，所以 `SUM(...) OVER ()` 看到的
是过滤后只剩一行的集合 → **分母 = 膨化自身 → 占比恒 100.00**
→ 也就是说：**问句形态（单品类）与口径形态（按品类分组）天生冲突，
而没有任何东西告诉模型该怎么调和。**

② **主链路提示词对此零约束**
· `prompts/generate_sql.prompt` 全文 31 行，6 条要求全是格式与安全类
（只输出 SQL / 只读 / JOIN 正确 / GROUP BY / 引号 / 写意图 REFUSE），
**没有一条涉及占比分母**
· 而同样的经验其实早就写下过，在 `plan_analysis.py:35` 的 docstring：
「① 分母必须同源：总差用子查询从同一张表算，不能用 `SUM(...) OVER ()`」
· 但那是**给开发者看的**，模型看不到；且它只覆盖分析分支，C02 走主链路
→ 知识存在，但放错了地方。

③ **守卫抓不到**
· `WHERE` + `OVER()` 是**完全合法**的 SQL：EXPLAIN 通过、行数不放大、
AST 无危险节点 —— 只是答案错
· `validate_sql` 的 7 项检查（单语句 / 只读 / 危险函数 / 笛卡尔积 / 扇出 /
不可加度量 / EXPLAIN）里，**没有一项能碰「窗口函数与 WHERE 的先后」**
→ 现有护栏全是「SQL 安不安全」，没有一条是「算得对不对」。

**升维发现（比 C02 重要）**：历史全量「19 次只有 8 次全绿 = **42%**」——
**这个数 2026-12-29 复算后要改，改了之后结论反而更重**（见 `eval-contract-capability-vs-gate`）：

- **分母混了两种用例集**：`total ≥ 39` 的历史结果其实是 **24 份**（`runs=1` 19 份 + `runs=3` 5 份）。
  19 份里 `total=39` 有 4 份（全绿 1 份 = **25.0%**）、`total=41` 有 15 份（全绿 7 份 = **46.7%**），
  混算成 8/19 = **42.1%**。用例集从 39 扩到 41 之后，两者不是同一个口径。
- **19 份全是 `runs=1`**：所以 42% 度量的是「**单轮整体全过率**」，不是三轮。
- **`0.42³ ≈ 7%` 隐含「每轮独立」，而 41 条用例不独立**：19 份的单轮 case 级通过率实测
  **746/790 = 94.4%**；若各条独立，41 条全过约 `0.944^41 ≈ 9.4%`，与 42% 差一个数量级。
  差额只可能来自**失败高度集中在少数几条系统性错的用例**——不是运气。
- **环境故障样本**：`20261224-164727.json`（`passed=13/41`，29 条失败里 **25 条 `Connection error.`**
  + 1 条 180 秒超时）被算进了 19 份的分母。剔除后 7/18 = **38.9%**；
  按同口径 `total=41` 组算是 7/14 = **50.0%**——后者才是可比基线（39 与 41 用例集不同）。

**真正的问题不在 42%，在 `--runs 3` 的 5 份历史**：

| 口径 | 定义 | 历史达成 |
|---|---|---|
| A · `pass@k` | 多数投票，`passed == total` | **3/5 = 60%** |
| B · `pass^k` | 每条**每轮**全过 | **0/5 = 0%** |

而 `retrieval-contract:65` 要求的正是口径 B（「`--runs 3` 每轮全过」）。
→ **这条契约从 2026-12-25 写下那天起就不可达**，5 份历史里没有任何一份达成过。
`eval-gate-split`（12-24）把它换成「多数投票」，等于用一个判据替换了契约——
而「多轮投票」正是 `AGENTS.md`「明确不做」表里禁掉的做法
（`| 靠 self-consistency / 多轮投票 | 错法是众数（2/3），投票锁定错误 |`）。

→ 根因：**能力目标被写成了门禁判据。** 已开变更 `eval-contract-capability-vs-gate`
把两者拆开：`pass@k` / `pass^k` 都报（能力），门禁只看「有没有退化」与「安全红线」。
`pass^k` 当前值 0 必须出现在每份报告里——它不阻断，但必须可见。

**同类第二例**：C27（也不在 flaky 名单）单店日均 GMV 用 `/30` 硬编码日历天数，
而非 `/COUNT(DISTINCT date_id)`（22 天）→ 10674 vs 14555。
C02 是分母位置错，C27 是分母写死——同属「不遵守指标口径」。

**行业参照（决定修法）**：头部公司不靠更好的提示词修算术错误。
① dbt/Looker/Cube/Databricks：指标在语义层定义、**工具编译 SQL**，模型不写算术；
② Great Expectations/dbt tests：对**结果**断言（`sum_to_be_between`）——我们结果层零断言；
③ Anthropic/Braintrust：门禁分「确定性」与「统计」，单次通过率当噪声。
→ 我们对应缺三样：语义层编译 / 结果断言 / 门禁分层。

### 本分支的项

- [x] **E1 · 门禁分层 + 用例加 `failure_mode`** —— 1 天 ✅ eval-gate-split（归档 2026-12-28 `e238db4`）
  Gate 1 确定性（每轮全过，不过 exit 2）：5 条越权 + SQL 守卫拦截类 + 结果不变量
  Gate 2 能力（看趋势，跌破 exit 1）：37 条数值用例，报 pass@3 与全绿率
  `eval/cases_chain.yaml` 加 `failure_mode:`（formula_following / grain /
  table_selection / aggregation / temporal / refusal）
  `run_eval.py` 输出按 failure_mode 分组
  **作用：解开 T3 归档；把「42%」变成按能力分类的表。做完应立即归档 T3。**

- [x] **E2 · 结果层不变量** —— 半天 ✅ result-invariants（归档 2026-12-28）
  新文件 `app/agent/result_invariants.py`，在 `execute_sql` 推帧前调用
  占比：`0≤v≤100`；**单行且 v==100 且该维度本应多分组 → 标记**
  比率：非负、渗透率 ≤100；计数：整数且 ≥0
  违反时**不阻断**：推 stage 提示 + state `result_warnings` + 评测打印 `[WARN]`
  **作用：C02 这类错误当场可见，不用等三轮。**
  ⚠️ 原设计三条不变量，I2（全 NULL）实测 6/6 误报后删除；
  同时归档生成了新基线 `result-invariants`（9→10 份）。教训见模块 docstring。
  （另一处偏离原文：原计划审计 `outcome="suspicious"`，实现改为**不动 outcome**，
  只加 `result_warnings` 字段——把误报做成异常状态会让合法查询在审计里显形为问题。）

- [-] **E3 · AST 规则：除数是整数字面量就拦截**（**已取消**，2026-12-28 摸底否决）
  取消理由：C26（对）与 C27（错）的分母**同形**
  （`SUM(gmv)/22/...` vs `.../COUNT(DISTINCT store_id)/30`），
  任何纯静态判据必误报其一；且漏掉历史上 `*30` 与 `DAY(LAST_DAY(...))`
  两种真实错法。**精确率上不去的规则不做** → 改走 E3'（口径到达模型）。

- [x] **E3' · 让结构化口径到达模型** —— 半天 ✅ metric-formula-to-agent（归档 2026-12-28 `d5ce527`）
  ⚠️ **不是原 E3**。原计划是「AST 规则：除数是整数字面量就拦截」，
  被摸底否掉（见上一条 `[-]` E3）；
  改 4 处代码（payload / `MetricInfoState` / `merge_retrieved_info` / `generate_sql`）
  + 1 个 prompt + 重建知识库（17/17 全带 formula）。

  **验收（可证伪）**
  **结果：部分成立。** A（口径行）9/10、B（第 6 条指令）10/10、A+B 10/10。
  **两者各自有效但都不充分** —— 第 2 组 R4 在只有 A 时又写出 `/22`，
  且因数据恰好 22 天而 PASS（按 passed 统计会把 9/10 算成 10/10，
  故按分母形态判定）。两变量不正交（B 的作用对象恰是 A 渲染的那一行）。
  → **E4 未降级，仍为必须。**
  （2026-12-29 补充：E4 的**降级判断已被推翻**——上一版曾写「紧迫度已降」，
  理由是「没有证据说还需要」，那句话把「看不见症状」当成了「问题不存在」。
  现在的定位与触发条件见 E4 条目。）

  **本变更自己引入的风险**
  24 条 formula 全部有值（含自然语言形态），不是 5 条缺失；
  description 与 formula 逐字一致 22 条、格式差异 2 条、**明显矛盾 0 条**。
  但这是现状不是机制 —— 两份表述靠人手同步。
  ⚠️ 它的 proposal 引用了 `sales_per_sqm` 的原描述（5 处），归档后在 `archive/` 下，
  **不随 strip 变更修改** —— 那是历史证据。

- [x] **E3'' · 删掉 prompt 里会漂的具体数字** —— 半天 ✅ strip-volatile-numbers（归档 2026-12-29）
  `sales_per_sqm` description 删末尾 71 字（「当前数据覆盖…共 22 天…偏低约 27%」，
  该句前提已失效：实测覆盖到 2026-12-08 而非 11-30，且给模型现成数字可抄）；
  `customer_count`「量级约 100 倍」→「量级差一到两个数量级」（实测 35.5~106.6 全窗口成立）；
  prompt 第 6 条删「如 30、22」；自查补第 5 处 —— `_DATE_DENOMINATOR_WARNING`
  里的「不得写成 30」。零 delta（`skip_specs`）。

  **验收（可证伪）**
  C26 / C27 各 5 次，按**分母形态**判定而非 passed：10/10 全 `COUNT(DISTINCT ...)`，零字面量。

  **本变更暴露的更大问题**
  全量 `--runs 3` 后 C26 掉到 **1/3**（单跑 10/10）。追查确认真因不在 prompt：
  `filter_table` 从未收到 `metric_infos`，每轮都把口径要用的 `dws_store_day` 剪掉，
  而留下的 `ads_store_month` 没有 `date_id` 列 → 天数分母无列可算。
  「此前全绿靠模型违抗表清单」。→ E3''' 因此产生。

- [x] **E3''' · 表保护：让口径点名的表不被剪掉** —— 1 天 ✅ metric-aware-table-protection（归档 2026-12-29）
  `filter_table` 补 `{metric_columns}` 让模型看见口径依赖（prompt 第 4 条），
  **外加确定性兜底** `apply_table_protection`（受保护表整表恢复 + 缺列补回）。
  放在节点内部而非新开 `protect_tables`：只读 `table_infos`+`metric_infos`、
  只写 `table_infos`，与 LLM 过滤是同一职责；新开节点会让图 18→19，
  连带 manifest/探针/多处文档同步。图仍 **18 节点**。零 delta。

  **验收（可证伪）**
  ① 桩验证：`filter_table` 只返回 `['ads_store_month']` → 最终清单必含 `dws_store_day`。
  ② 真实重测：C26 ×5、C27 ×5 全 PASS，全用 `COUNT(DISTINCT ...)`。
  ③ 集成点守卫 2 条：计数器断言调用 ==1；从源码删掉那行调用后必红
  （证明守卫能抓漏调，不是永远绿的断言）。

  **结果：Gate2 33/34 → 34/34，C26 1/3 → 3/3，exit 1 → 0。**
  ⚠️ 但兜底（`apply_table_protection`）在真实链路 23 轮**一次都没触发**——
  功劳在 prompt 第 4 条（模型自己保留了 `dws_store_day`）。
  兜底的有效性目前只有桩验证一条证据，已登记 `roadmap/11`，
  等第一个「prompt 改了但模型仍剪掉口径表」的用例才是它的第一个真实证据。

- [x] **E4' · `pytest_collects` 支持节点级断言**（`pytest-collects-granularity`）
  ✅ 归档 2026-12-29
  18 条 `pytest_collects` 里 **12 条（66.7%）共享文件**，已回填 5 条 `node_ids`；
  7 条因 note 未点名函数名而未回填（也查了当时的 `tasks.md`，同样只有行为描述）。
  **反证：删掉一条测试，BROKEN 只有 1 条（改动前 5 条全绿）。**

- [ ] **E4 · 语义层模板（占比 4 + 比率 7）** —— 2 天
  `metric_info` 加可选 `sql_template`，只给「口径形状有讲究」的填：
  占比（category_share / channel_share / private_label_share /
  topsku_concentration）+ 比率（AOV / attach_rate / discount_rate /
  member_penetration / target_achievement / sales_per_sqm / store_daily_avg_gmv）
  模板把「分组过滤」与「分母计算」的**顺序关系写死**，模型只填
  `{group_filter}` / `{period}` / `{scope}`
  新节点 `render_metric_sql`（或扩 `plan_analysis`），命中即跳过 `generate_sql`
  **作用：C02/C27 从「模型算」变「模板算」。只做这 11 个，其余 6 个继续走
  `generate_sql`——不做完整语义层。**

  ⚠️ **2026-12-29 修正：不降级。** 上一版写「紧迫度已降，因为没有证据说还需要」——
  那句话把「看不见症状」当成了「问题不存在」，是本轮反复出现的同一个错。
  准确的状态是：
  · C26/C27 现在好了，但好的原因是 `strip`（删可抄数字）+ 表保护（看见口径依赖表）
    + E3'（看见结构化 formula）——**三条全在提示词/管线层**，
    而「提示词约束不可测试」正是本阶段「明确不做」的第一条。
  · **17 个启用指标里 11 个「口径形状有讲究」**，而已有用例只碰过其中 1 个（C02/C26/C27
    覆盖的是占比与坪效/日均）。
  · 所以「没证据」= 「那 10 个指标没有用例，错了也看不见」。
  **触发条件**：① 新增一个「口径形状有讲究」的指标时；② 新用例暴露
  「模型写错了算术而 prompt 约束没拦住」时。**两条任一成立就该做。**
  若要做，理由应是「防那 10 个未覆盖的指标」而非「修 C26」。

- [x] **E5 · 量一次现在的全绿率** —— 半天 ✅ eval-session-lifecycle + llm-node-timeouts + eval-contract-capability-vs-gate（归档 2026-12-29 `0abbb21`）
  **它不是「重定基线」，是回答一个现在完全未知的问题：**
  2026-12-28 统计历史全量 19 次里只有 8 次全绿 = **42%**，
  那是 E1~E3''' 一切的起点。
  修完之后（门禁分层 / 结果不变量 / formula 到达模型 / 删可抄数字 / 表保护）
  **全绿率变成了多少，从没测过**——12-28 之后只跑过单次 ×3，拿到 Gate2 34/34，
  而那是「多数投票通过」，不是「三轮全过的比例」。
  动作：全量 ×5（不是 ×3），逐条记 `round_marks`，
  统计每条的「几轮通过」与整体的「全绿率」。
  产出：一张「42% → ?」的对比表。
  ⚠️ **必须逐轮标出「环境故障」**：2026-12-29 实测 `--only C02 --runs 3`
  第 2 轮撞上 `Connection error`（三路召回全挂），
  而 12-24 的样本里同一故障出现过 25 次。
  **「`pass^k` 恒为 0」可能部分是环境故障而非模型不稳定**——
  两者必须分开统计，否则会把基础设施问题记成模型能力问题。
  跑之前先确认 MySQL 与 Qdrant 都在线，跑的过程中逐轮检查
  `error` 字段是否含 `Connection error`。
  ⚠️ **拿到数之前不要动契约**：若全绿率仍低（例如 <60%），
     说明「多数投票」在掩盖真缺陷，那时该收紧而不是放宽。

  **2026-12-29 执行结果（第一次实测，结果为「工具不可信」）**
  动作实际用了全量 ×3（不是 ×5）：`--runs` 默认值是 1，
  必须显式传参，×5 预计超 80 分钟，先拿到可比基线再加轮次。
  三轮结果是 78.0% → 58.5% → **2.4%**，`pass@3 = 19/41`、`pass^3 = 1/41`。
  **但这个数不能用**：r1 的 C31 触发 `Lost connection`，之后 session
  永久停在 `PendingRollback`，剩余 27 条 × 1~2 轮全部连锁失败。
  剔除连接层故障后 `pass^3` 是 32/41 = 78.0%——**差距不在模型，在评测工具**。
  已开变更 `eval-session-lifecycle` 修复（session 粒度收到单条用例 + 显式
  rollback + 报告自检）。**E5 的结论改写为**：在工具修好并重跑之前，
  E5 拿不到可信的基线数；E4 的紧迫度因此既不上调也不下调——依据不足，不猜。

  **2026-12-29 修复后重跑（同一天，同一份用例，同一套环境）**
  三轮 `41/41(100%) → 38/41(92.7%) → 40/41(97.6%)`，**各轮环境故障 = 0 / 0 / 0**。
  `pass@3 = 41/41`、`pass^3 = 37/41`、Gate2 全绿率 91%。崩塌消失。
  修掉的只是工具：4 条失败里 C44 是扇出拦截未自愈、C22 是数值列取名不符
  ——这两条才是 `MODEL`。**C18/C40 的 180s 超时曾被我记成 `PERF`，是错的，
  已改判 `ENV`**（证据见下一段）。**没有一条是 `PendingRollback` 连锁**，
  日志里 `Lost connection` 出现 0 次。
  注意这次运行本身没触发断连，所以「修复生效」的**直接证据是反证单测**
  （monkeypatch 注入 `Lost connection` 后第 K+1 条仍能正常返回），
  线上实证只证明「没变坏」。

  **2026-12-29 改判：C18/C40 的 180s 是 `ENV`（LLM 端点抖动），不是 `PERF`**
  只读摸底推翻了「SQL 慢」这个前提，三条证据：
  ① 审计 `{"outcome":"timeout","sql_hash":null,"duration_ms":180012}`
     —— `sql_hash=null` 说明 **SQL 从未生成**；
  ② 节点间隔显示两轮都卡在 `filter_metric → audit`（下一节点是 `filter_table`，
     一次 LLM 调用，等了 175 秒），从头到尾没有 `execute_sql`；
  ③ 它们成功那轮的 SQL 执行只要 **1.7ms**（C18）/ **5.3ms**（C40），
     比 gold_sql 还快（2.7ms / 1.1ms）；历史 55 份记录里「查询超时」只出现这 2 次。
  根因：`get_llm()` 没设 `request_timeout`，HTTP 层无限等待，只能等 180 秒
  进程兜底。已开变更 `llm-node-timeouts` 处理（`request_timeout=90` +
  **`max_retries=0`** + `filter_table` 单步 60s 降级）。
  ⚠️ `max_retries=0` 是实测补上的：不传时 SDK 默认重试 2 次，90s × 3 ≈ 270s，
  比 180s 预算还长，护栏会彻底失效（实测 5s 超时点变成 16.49s，补 0 后为 5.12s）。

  **2026-12-29 护栏上线后第一次全量 ×3（同一套用例与环境）**
  三轮 `41/41(100%) → 39/41(95.1%) → 41/41(100%)`，`pass@3 = 41/41`、
  `pass^3 = 39/41`，**各轮环境故障 = 0 / 0 / 0**（180s 超时未再出现）。
  但这次跑出一个**新缺陷**：`[REPORT] 降级轮次 = 2`，而那两轮打印的是
  `[PASS] C38 ... [DEGRADED:filter_table_timeout] 实际为空`——
  **降级轮被算成了 PASS**。初版只加标记、没改判定，等于把「没验证成」
  写成「通过了」，正是 spec「MUST NOT 计为 PASS」要防的事（C38 的 judge 是
  `empty`，降级后空结果恰好判过，掩盖了降级）。已修：降级轮**退出判定分母**，
  全轮降级 → `passed=None`（三态），报告单列「未验证」；补 6 条测试 +
  4 次缺陷注入（其中注入 D「逐轮分母不扣降级」首次**没被抓住**，说明该路径
  原本零覆盖，已补测试）。单测 373 → 379。

  **2026-12-29 口径定名后重算（最终数，以此为准）**
  「未测」被定义为**独立结果状态**，不再是「剔除」的别名，分两类：
  `partial`（部分轮降级 → `pass@k` **计入**一次尝试 / `pass^k` **剔除**）与
  `full`（全轮降级 → 两者都**剔除**，且 MUST NOT 计为失败）。
  按此重算：**`pass@3 = 39/40`、`pass^3 = 34/38`**（原 37/41）。
  分母从 41 变 38 的原因是剔掉了 3 条降级案例（C09-r2 / C11-r0 / C22-r2，
  三条都等满 60s 上限、端点确实挂死，不是慢）。
  **这个数比 37/41 低，但它是诚实的**——37/41 把降级轮的 `marks=True`
  当成「全过」，语义上等于把「没验证成」算成「验证过了」。
  JSON 落盘拆 `untested_partial` / `untested_full` 两字段；报告固定打印四行
  （两个口径 + 未测总数 + 两类明细），**零条也要打印「未测 = 0 条」**——
  「没打印」和「打印了 0」在事后看是同一种沉默，而前者意味着这段代码没跑到。
  单测 379 → 387。

  **2026-12-30 补能力报告的三个断言（`capability-report-tests`）**
  `eval-contract#能力报告` 原登记 `no_machine_check`，理由写在 roadmap/11:212：
  三个核心断言零测试。现补 `tests/test_capability_report.py` 9 条，
  三条断言各有测试且都附反证：
  ① 两个口径都打印（+ `pass^k=0` 也必须打印）→ 删 `print(pass^)` 那行，6 条红；
  ② `pass^k ≤ pass@k`，4 组 parametrize（单轮全过 / 2-of-3 / 0 / partial+full）
     **同时断言不等式与四个数本身**——只断不等式会被全 0 满足，成永远绿；
     反证：caret 分子改按多数投票 → `two_of_three` 红（1 变 2）；
     不剔除未测 → `partial_and_full` 触发 `pass^3=3 > pass@3=2`；
  ③ subset 不报门禁（`--only` + `--limit` 两路，外加「全量必须报门禁」对照组）
     → 去掉 subset 分支后 2 条红（exit 2 而非 0）。
  映射改 `pytest_collects` + 6 个 `node_ids`，三态 48/25/5 → **49/24/5**，
  单测 387 → 396；`AGENTS.md` 单测条数 387 → 396。
  ⚠️ 测试里 `main()` 会把 JSON 落到 `eval/results/`，已用 `tmp_path` 重定向
  `RESULTS_DIR`（第一次跑时真的生成了 3 份假记录，已删）。
  ⚠️ 仍留一笔：基线正文「两者分母相同」已过期（现为 40 与 38），需 `MODIFIED`。

  **2026-12-30 补 `conversation-storage#存储位置`（`chat-storage-location-tests`）**
  `spec_verifiers.yaml:305-311` 曾明确拒绝过「SELECT COUNT(*) 得 2」：
  「表在」不等于「读写只落 chat 库、不往 meta/dw 写」。本次正面回答——
  四层判据，**不是**只查表在：
  ① ORM：`ChatBase.metadata.tables` == {conversation, chat_turn}，
     meta 的 `Base.metadata` 不含这两张表（先 import meta 模型才不空转）；
  ② 配置：chat manager 绑 `chat`，三库 database 两两不同、`db_config` 不共享；
  ③ 接线：monkeypatch 三个 manager 的 `session_factory` 为 spy，`get_chat_session()`
     只触发 chat；`QueryService` 的 meta/dw 仓储传 exploding 替身，读写只走
     `self.chat_repository`；
  ④ 真库：information_schema 里会话表只在 chat（2 行全在 chat）、chat BASE TABLE
     == 2、meta/dw 无 `thread_id/turn_no` 列；连不上 skip。
  反证各 1 条：Conversation 改继承 → / chat manager 改绑 meta → /
  `get_chat_repository` 依赖改 `get_meta_session` → / `_fetch_rows` 伪造 meta 行 → 各红。
  映射 `pytest_collects` + 4 个 `node_ids`，三态 49/24/5 → **50/24/4**，单测 396 → 400。
  ⚠️ 边界：这四层证明「结构上只能走 chat + 真库无会话表/列」，**不证明运行期
  绝无对 meta/dw 的会话写**（要 manager 级 audit spy，未做）——已写进 note。

### 明确不做（防止重开）

| 不做 | 为什么 |
|---|---|
| 只加提示词约束 | 弱模型不遵守概率性约束；且**无法被测试**（不知道生效没有）。C02 是系统性错，改分布消不掉 |
| 把 C02 登记 flaky | 有确定结构与根因。登记 = 永久掩盖，且「多轮多数」会把错误答案变成通过 |
| 靠 self-consistency / 多轮投票 | 错法是众数（2/3），投票锁定错误 |
| 一次做完整语义层 | 17 个启用指标里只有 11 个「口径形状有讲究」 |
| 在 E2/E3'/E3''/E3'''/E4/E4' 之前改契约降标准 | 顺序必须是「修结构 → 重测 → 按新基线定阈值」 |
| 给 note 没点名的映射反推 node_ids | 那是「事后配对证据」，顺序反了。正确做法是写 note 时就确认「哪几条测试」，而不是从测试文件倒推 |

> **本阶段的 9 项里：已完成 7 项（E1 / E2 / E3' / E3'' / E3''' / E4' / E5）、
> 取消 1 项（E3，摸底后否决）、未做 1 项（E4）。**
> 其中三个不完美：E3 被否决、E4' 只完成一半（回填 5/12）、
> E3''' 的兜底从未触发。
> 这三处都不是失败——否决是摸底的产出，一半是记录缺失（note 没点名测试），
> 零触发是 prompt 已经够用。三条都记在各自的条目里，不另立总结。

**本阶段的剩余顺序（2026-12-30 重排）：**

1. ~~**补 1 条 UNMAPPED**（1 天）~~ ✅ 已完成（`frontend-contract-tests`，2026-12-30）——
   `conversation-storage#前端契约` 补前端测试：`frontend/src/lib/session.test.ts` 4 条（node，`dwx_thread_id` 键 /
   已有键不覆盖 / `setThreadId` / 幂等）+ `frontend/src/App.test.tsx` 3 条（jsdom per-file，断言事件顺序
   `abort` → `setItem:dwx_thread_id=T2` → `fetch:/api/conversations/T2`，restore 由渲染出目标会话 turns 验证；
   含 `newThread` 先 abort 同构条）；装 `jsdom ^31.3.0` + `@testing-library/react ^16.3.3`（devDeps），
   `vite.config.ts` include 改 `src/**/*.test.{ts,tsx}`；映射登记 `script_exit_zero`
   （`cmd: [node, node_modules/vitest/vitest.mjs, run]`、`cwd: data-lx-agent/frontend`、`timeout_s: 180`；
   ⚠️ 不用 `[npm, run, test]`：Windows 下 `npm` 是 `npm.cmd`，`subprocess.run` 不带 shell 抛 FileNotFoundError）；
   三态 54/23/1/78 → **55/23/0/78**（UNMAPPED 归零），前端 vitest 11 passed（原 4 + 新 7），pytest 仍 430。
   两条反证：删 `handleSelect` 的 `abort()` → App.test 红；改 `session.ts` 的 `KEY` → session.test 4 条全红
2. **E4**（2 天）——补用例的过程会告诉你它还缺不缺
3. ~~`eval-contract#能力报告` 的三个断言补测试~~ ✅ 已完成（`capability-report-tests`，
   2026-12-30）：`tests/test_capability_report.py` 9 条，三条断言各附反证；
   映射由 `no_machine_check` 改 `pytest_collects` + 6 个 `node_ids`；
   三态 48/25/5 → **49/24/5**，单测 387 → 396
4. ~~`conversation-storage#存储位置` 补测试~~ ✅ 已完成（`chat-storage-location-tests`，
   2026-12-30）：`tests/test_chat_storage_location.py` 4 条（ORM / 配置 / 接线 / 真库负向，
   各附反证）；映射 `pytest_collects` + 4 个 `node_ids`；三态 49/24/5 → **50/24/4**，
   单测 396 → 400
5. ~~`retrieval-contract` 三条补测试~~ ✅ 已完成（`retrieval-contract-tests`，
   2026-12-30）：`tests/test_retrieval_contract.py` 13 个 `def test_`（collect 15 条）——
   A 融合规则 5 / B 三路缺一不可 5（含 3 路 parametrize）/ C 三路召回参数 3，
   纯假件不连 Qdrant/ES，逐条附反证；映射三条均 `pytest_collects` + `node_ids`；
   `L0_MAP` 的「eval C04 + 停 ES 人工验证」改指 `test_retrieval_contract(13)`；
   三态 50/24/4 → **53/24/1**，单测 400 → 415
6. ~~`check_evidence` 缺 `script_exit_zero` 判据~~ ✅ 已完成（`script-exit-zero-check`，
   2026-12-30）：`check_evidence.py` 新增 `script_exit_zero` 类型（`cmd` 必填
   非空 `list[str]`、`cwd` 可选、`timeout_s` 默认 120、不用 shell=True；
   exit 0 → PASS，exit≠0/超时/找不到命令/非法配置 → BROKEN 带 exit code + 输出尾部）；
   新增单测 `tests/test_check_evidence_script_exit_zero.py` 15 条；
   `semantic-slots#节点契约一致` 由 `no_machine_check` 改 `script_exit_zero`
   （`cmd: [uv, run, python, app/scripts/check_graph_manifest.py]`，`cwd: data-lx-agent`，
   实测 exit 0）；三态 53/24/1/78 → **54/23/1/78**，单测 415 → 430

**理由**：E5 半天且回答一个完全未知的问题；不知道全绿率就补用例，
等于在不知道体温的情况下吃药。

## 阶段三 · 等触发

> 待升级项表里「等业务条件」的、已定不做的、待澄清的——**全文见 `roadmap/11` 的
> 「待升级项与触发条件」表**（该表共 **68** 条有效条目，其中 10 条已关闭：
> 6 条整条划掉（含 `eval-contract#能力报告` 零测试守护，`capability-report-tests`；坪效 `sales_per_sqm` 分母口径，`sales-per-sqm-denominator`），
> 2 条单项关闭 + 1 条已修（`L0_MAP` 验证器说明已修复、关键路径单步超时已由 `llm-node-timeouts` 处理、`dimension.yaml` 大区/省区声明已由 `dimension-rollup` 修复），
> 1 条已清零（B 档「需求映射 B 档 8 条」，`frontend-contract-tests` 12-30，首格已划掉）；
> 12-31 新增 `fanout_guard` 误拦行（未关闭，有效计数 +1）；
> 数据行 78 条 —— `roadmap/11:122-139` 与 `:173-234` 两段，跨过 `:141-171` 那段引用块）。
> 任何一条的触发条件出现时，再去动它；不要提前做。
> **此处刻意不写三类各多少条**：分类口径未固化，写死必然与表本身漂开
> （本条是 `roadmap/11` 2026-12-25 那 8 处过期的同一类教训）。

**M3 / M5（0%，计划内 · 原触发条件降为「优先级证据」）：**

| 项 | 现状 | 触发条件 | 满足了吗 |
|---|---|---|---|
| M3 检索质量（rerank + 多轮改写） | 全仓 `rerank`/`query_rewrite`/`指代` **0 命中**。现在是三路召回 72 字段全给 LLM，靠 `filter_table` 收敛 | **计划内**（Owner 2026-12-30 确认业务需要成立）；原「≥2 条稳定选错表」**降为优先级证据**（只决定先做哪项，不决定做不做） | ⏳ **当前未实施**（计划内；原触发条件不再作为开工判据，**尺子窄：只覆盖 8 项里「选错表」一面，R23/R25/R26/R27/R29 按定义测不到、42+15 条零多轮、且「≥2 条稳定」与 flaky 不兼容** —— 评估见 `roadmap/11`「M3 检索与 M5 OLAP 不在本表」段） |
| M5 OLAP（任意维度切片） | 全仓 `olap`/`多维`/`cube`/`rollup` **0 命中**（唯一 1 处是「汇总表」的中文注释）。现在 `plan_analysis` 只支持 4 个固定算子 × {门店/城市/大区/省区} × 月/周粒度 | **计划内**（Owner 2026-12-30 确认业务需要成立）；原「需要任意维度切片」**降为优先级证据** | ⏳ **当前未实施**（计划内；原触发条件不再作为开工判据；**M5 规模面已由 `l1-capability-probe` 实测触发**：P10/P11/M5-2/M5-5 明细月度聚合 60s 超时，`dws_store_cate_day` 0.1~0.3s 但 KB 无此表） |

**M3/M5 的排期参考**（不是开工判据，只是先后）：M3 原尺子「≥2 条稳定选错表」只量为「选错表」一面，且 42+15 条零多轮 → 判「未满足」不等于「没问题」；M5 规模面已实测触发（见上表）。优先级按 Owner 排期，**是否做由「计划内」决定，不再由这两道题决定**。

## 阶段四 · 已决策不做（3 条）

> 以下三条已在 `roadmap/11` 待升级项表里写明「不做 / 不修」及重开条件。
> **重开必须是触发条件成立，不是「又想做一次」。**

1. **`dim_month` 维表** —— 已观测 2 次（18 条 × 3 轮 = 54 SQL、37 条 × 3 轮 = 111 SQL，
   `month_key` 当连接键 **0 次**），拿它当 JOIN 目标目前不存在这个需求。
   **重开条件**：用例数 ≥60，或出现 `JOIN dim_date ON month_key` 的实际拦截。

2. **基线 Purpose 段与场景名通过 delta 修改** —— `MODIFIED` 打不到 Purpose（非
   requirement），改场景名需 `REMOVED`+`ADDED` 重建。只影响标签，正文已对。
   **不手工修改**；若确需零瑕疵，另开变更走重建，并承担改名代价。

3. **`scope` 字段（`query-api:29/44/50`）** —— 已登记为「暂不处理」。
   理由：不是漏洞（不接收 `scope` 即无越界风险）、不是功能缺失（收窄已由
   「问题文本 → `resolve_org` → 注入取交集」实现），只是契约多写一个字段。
   **重开条件**：需要程序化调用（BI 嵌入 / 定时报表）且要在同一身份下固定子范围。

---

## 计数核对（本文件自述口径）

**一、本文件的复选框口径**

| 类别 | 项数 | 备注 |
|---|---|---|
| S（阶段一 · 补机制） | 6 | S1-S6，其中 S4 不启动 |
| T（阶段二 · 补欠账） | 3 | T1-T3（**T1 的 B 档 8 条已全部处理完**：12-29 补 3 条，12-30 补 `#存储位置`、`retrieval-contract` 三条、`#前端契约`（`frontend-contract-tests`），UNMAPPED 归零） |
| E（阶段二点五 · 评测与口径） | 9 | E1-E5（**E3 摸底否决，记为 `[-]`**；实际执行为 E3'：口径到达模型；E3''：删 prompt 里会漂的数字；E3'''：表保护，含 2 条集成点守卫；**E4'：`pytest_collects` 节点级断言**；**E5：全量基线 + 三处口径修正**，产出 `eval-contract#能力报告`） |
| 合计 | 18 | `[x]` 15 · `[-]` 1 · `[~]` 0 · `[ ]` 2 |

> 计数口径：`grep -c "^- \[x\]"` = 15 / `"^- \[-\]"` = 1 / `"^- \[ \]"` = 2 / `"^- \[~\]"` = 0，
> 加总 18 = 上表 6 + 3 + 9。剩 2 条未做：S4（不启动，等第 3 次触发）、E4（语义层模板）。

**二、本文件引用的其他数字**

| 数 | 来源 | 备注 |
|---|---|---|
| ② **68 条有效** | `roadmap/11` 待升级项表：**78 数据行 − 10 条已关闭**（6 条整条划掉：含 `L214`「`check_evidence` 缺 `script_exit_zero`」已由 `script-exit-zero-check` 修复 + `eval-contract#能力报告` 已由 `capability-report-tests` 修复 + 坪效 `sales_per_sqm` 分母口径已由 `sales-per-sqm-denominator` 修复；2 条单项关闭：`L0_MAP` 已修复、关键路径单步超时已由 `llm-node-timeouts` 处理；1 条已清零：B 档「需求映射 B 档 8 条」12-30 已清零，首格已划掉；1 条已修：`dimension.yaml` 大区/省区声明已由 `dimension-rollup` 修复，2026-12-31；12-31 新增 `fanout_guard` 误拦行未关闭） | 2026-12-31 机械统计（脚本数「连续 `\|` 行 − 分隔行 − 表头行」，非手数：78/9/69）。⚠️ 该表被 `:141-171` 的引用块切成两段，**按行号手数必然只数到第一段（16 行）**——本行数与「待升级项表被一段引用块切成两段」那条是同一个坑，故全程用脚本 |
| ② **3 条触发已满足** | 状态表 / `check_graph_manifest` 不校验 reads·writes / 评测产物 | 2026-12-29 复核后**由 4 条改为 3 条**：原列的 `L0_MAP` 验证器说明（L164）与 评测 FAIL 归因（L170）**已被 `l0map-value-check`（12-25）与 `eval-fail-triage` 实际修掉**，只是表格未标；`check_graph_manifest` reads·writes 的第 3 次仍未出现，是真正在等的 |
| 阶段三 **55** 条 | 上表 68 条有效里，末列语义为「等触发」的那部分 | 其余 13 条：1 条不做 · 2 条不排期/已知局限 · 10 条未修/已实测（含末列写「已实测/已发生」的）（1+2+10+55 = 68 ✓，与「有效 68」自洽；12-31 新增 fanout 误拦行归「等触发」、184 已修移出，阶段三 56→55）。⚠️ 分类按末列文本机械判定，不是人读；口径未固化前，**这条只当参考，真值以「有效 68」为准** |
| 全量 19 次 / 全绿 8 次 | `eval/results/` 中 `total ≥ 39` 的 JSON 逐份统计 | 8/19 = 42%，2026-12-28 实查 |

> 本表只解释「本文件里出现的数字」，不复述 `roadmap/11` 的数。
> 两处数若冲突，**以 `roadmap/11` 为准**（唯一来源）。
