# 任务清单 · 关键路径 LLM 节点护栏

## 一、`get_llm()` 加 `request_timeout`

- [x] 1.1 `app/agent/llm.py`：`kwargs` 增加 `request_timeout=90`
- [x] 1.2 常量提到模块级（`LLM_REQUEST_TIMEOUT_S = 90`），注释写明三条约束与
      「为什么是 90」（71 < 90 < 180，且 90 = 180/2）
- [x] 1.3 **必须显式设 `max_retries=0`**

      ⚠️ 本条原写的是「**不加** `max_retries`」，实测推翻了它，此处按实测改。
      不传 `max_retries` 时 `ChatOpenAI.max_retries = None` → OpenAI SDK 取
      默认值 **2**（= 共 3 次尝试）。实测（2026-12-29）：`request_timeout=5`
      对着永不响应的端点，**16.49 秒**才抛 `OpenAITimeoutError`
      （3 × 5s + 指数退避）；补 `max_retries=0` 后重测为 **5.12 秒**。
      换算到 90 秒 = **约 270 秒 > 180 秒进程预算**，护栏会彻底失效，退化成
      原来那个「烧满 180 秒、整轮无结果」的状态——正是本变更要修的东西。

      结论：不是「不加」而是「显式设 0」。「不写」不等于「没重试」，
      默认值是 2 这件事必须钉在代码里，靠注释和测试守住
      （`test_get_llm_sets_request_timeout_and_zero_retries`）。

## 二、`filter_table` 单步超时 + 降级

- [x] 2.1 抽出 `FILTER_TABLE_TIMEOUT_S = 60` 常量，写清取值理由

      `filter_table` 单节点实测（2026-12-29，537 个未降级样本）：
      **P50 6.54s / P90 24.66s / max 58.55s**。
      60s 阈值 = P90 的 **2.4 倍**，且 537 次正常调用里仅 1 次达 58.55s
      → 阈值从未误伤。

      ⚠️ 此处曾写「历史 P50 20~40 秒」，那个数是**误用了 `elapsed`（整条查询
      耗时，runs=1 的 P50 = 16.78s）**当成单节点耗时，不是轮次累加。
      两者不是同一个口径：`elapsed` 是「`QueryService.query` 全程」，
      `filter_table` 只是其中一步。
- [x] 2.2 LLM 调用包 `asyncio.wait_for(..., timeout=60)`，超时抛 `TimeoutError`
- [x] 2.3 超时后降级：**保留全部候选表**（不剪表）原样放行

      ⚠️ 本条原写的是「继续走确定性表保护（`apply_table_protection`）」，
      实现时删掉了这次调用，因为它在这里是**死代码**：降级发生在 LLM 调用处，
      剪裁发生在其后第 2 步，降级时还没剪过任何列，两条保护规则
      （`need <= have` 就跳过）必然都不触发。留着它会让人误以为降级路径
      也做了列保护。保留语义、去掉误导性调用。
- [x] 2.4 降级时推 `stage` 帧「表筛选超时，已保留全部候选表」
- [x] 2.5 `DataAgentState` 增加 `degraded: NotRequired[Optional[str]]`，
      降级时写 `"filter_table_timeout"`
- [x] 2.6 审计：`audit()` 增加 `degraded` 参数，`_audit_turn` 从 state 读出来传入；
      `outcome` **不变**
- [x] 2.7 禁止：静默用全表（不推帧 / 不记标记 / 评测不计数，三者缺一即缺陷）

## 三、评测：DEGRADED 计数 + 可信性自检

- [x] 3.1 评测读 `state.degraded`，该轮记为 `DEGRADED`（既不算 PASS 也不算 FAIL）

      ⚠️ **本条第一次实现错了，是全量 ×3 才发现的**：初版只给降级轮加了个
      `[DEGRADED:xxx]` 后缀，**判定照旧把它算作通过轮**。实测输出：
      `[PASS] C38 ... (r0, 65.1s) [DEGRADED:filter_table_timeout] 实际为空`
      ——那一轮降级后没剪表、答案为空（judge 是 `empty` 所以恰好判过），
      主标记仍是 PASS，读日志的人以为正常路径跑通了。
      **标记不等于判定**：只有标记没有判定，等于把降级伪装成通过，
      正是 spec「MUST NOT 计为 PASS」要防的事。
      已改为：降级轮**退出判定分母**（`passed=None` 表示全轮降级的三态），
      并补 6 条测试 + 4 次缺陷注入（A 降级轮回分母 / B 全轮降级判通过 /
      C 报告分母不排除 / D 逐轮分母不扣降级，D 首次未被抓住 → 已补测试）。
- [x] 3.2 `_print_trust_check` 打印
      `[REPORT] 各轮环境故障 = r0 ?/41· r1 ?/41· r2 ?/41`（逐轮，不合并成一个数）
- [x] 3.3 打印 `[REPORT] 降级轮次 = N（filter_table 超时降级 a / 其他 b）`
- [x] 3.6 **两个口径对降级的处理必须不同，且各自写明**

      `pass@k`（多数投票能不能过）**不剔除**降级轮：降级后仍给出了答案，
      当作一次「尝试」是合理的；它检验「答得对不对」，不是「有没有走最优路径」。
      `pass^k`（每条每轮全过）**剔除任何含降级轮的用例**：因为「每轮全过」
      要求每一轮都验证成「过」，而降级轮是**未验证**，不能算过。

      ⚠️ 统一前这里是矛盾的：各轮通过率已把降级轮剔出分母（40/41/39），
      但 `pass^k` 仍用 `all(round_marks)`——降级轮的 `marks` 是 `True`，
      于是「未验证」被当成「已验证」。实测 3 条降级用例全被算成全过：
      `pass^3 = 37/41`；诚实的数是 **34/38**（剔除 C09 / C11 / C22）。
      **这个数比 37/41 低，但它是诚实的。**

- [x] 3.7 **给「未测」定名，并分 `partial` / `full` 两态**

      「未测」是**独立的结果状态，不是「剔除」**。定名前只有「剔除」这个
      动作没有状态名，读者无法从两个数字反推出「谁被剔了、为什么」。

      | 状态 | 定义 | `pass@k` | `pass^k` |
      |---|---|---|---|
      | `partial` | 至少一轮降级、至少一轮有效 | 计入 | 剔除 |
      | `full` | 全轮降级，无任何有效结果 | 剔除 | 剔除 |

      两条禁令：MUST NOT 把 `partial` 计为通过（把「未验证」当成「已验证」）；
      MUST NOT 把 `full` 计为失败（把「没测成」当成「测出错了」）。
      报告固定打印两行（即使为空也打「无」）。JSON 拆成
      `untested_partial` / `untested_full` 两个 id 列表。

      两次缺陷注入均已复现：full 计入 `pass@k` → 3 条测试红；
      `not r['passed']` 判失败 → `test_full_not_counted_as_failure` 红。
- [x] 3.4 `_print_trust_check` 增加第三条触发条件：某轮通过率比其余轮低 20pp 以上
- [x] 3.5 三条触发都只警告、不阻断退出码

## 四、验收

- [x] 4.1 **反证 1**：monkeypatch 让 `filter_table` 的 LLM 调用永不返回
      → 60 秒后必须降级（返回全部候选表）+ 推 `stage` 帧 + 记 `DEGRADED`，
      **且该轮仍能出结果**（`test_filter_table_degrades_when_llm_never_returns`）
- [x] 4.2 **反证 2**：让 `get_llm` 的调用永不返回 → 90 秒必须抛超时，
      **而不是等 180 秒**。实测 `request_timeout=5 + max_retries=0` → 5.12s
      （未设 `max_retries` 时为 16.49s，见 1.3）
- [x] 4.3 单测：降级路径 / `degraded` 标记 / 不静默，共 11 条
- [x] 4.4 全量 `--runs 3`，确认 `[REPORT] 各轮环境故障` 与 `降级轮次` 两行打印正常

      第一次（护栏刚上线）：`各轮环境故障 = r0 0/41· r1 0/41· r2 0/41`、
      `降级轮次 = 2`，但**跑出了 3.1 的缺陷**（降级轮被记成 PASS）。
      修复降级判定后重跑第二次：`pass@3 = 41/41`、`pass^3 = 37/41`、
      `各轮环境故障 = r0 0/40· r1 1/41· r2 0/39`、`降级轮次 = 3`、
      `各轮通过率 = r0 40/40(100.0%) / r1 39/41(95.1%) / r2 37/39(94.9%)`。
      三态已生效：3 条降级轮的输出是
      `[DEGRADED] C11 ... （filter_table_timeout，本轮不计入判定）`；
      每轮分母按降级数扣除（r0 40 / r1 41 / r2 39），与 JSON 里
      `round_degraded` 逐轮统计一致。
- [x] 4.5 `check_contracts.py` 八条探针 PASS

      实测：①②③⑤⑥⑦⑧ 全 OK；④ 在勾完本清单前报「tasks 有未完成项」，
      那是本变更自身进度，不是缺陷。⑥ 报告「14 组数字与真值一致」，
      单测条数 379 已同步。

## 五、改判 C18/C40：`PERF` → `ENV`

四处必须都改，且都必须带证据（否则下次又被记回 `PERF`）：

- [x] 5.1 `TEMP-work-plan.md` 的 E5 条目
- [x] 5.2 `AGENTS.md` 的 flaky 段
- [x] 5.3 最近一次评测结论（`eval/results/20261229-181829.json` 对应的口径说明，
      落 `TEMP-work-plan` 或评测报告文字处）
- [x] 5.4 `roadmap/11` 的相关行

改判依据（三句，必须同现）：`sql_hash=null`（SQL 从未生成）+
卡在 `filter_metric → audit`（下一节点 `filter_table` 是一次 LLM 调用，
不是 SQL 执行）+ 历史 55 份记录从不超时。

## 六、文档

- [x] 6.1 `openspec/roadmap/11-进度总览.md` 加待升级项
      「关键路径上的 LLM 节点没有单步超时」
- [x] 6.2 `AGENTS.md` 单测条数随实际值更新（探针⑥ 会校验）
      `362 → 373`（本变更 +11 条：10 条 `test_llm_node_timeouts.py`
      + 1 条随 session 改动补齐的断言）

## 验收说明：降级不是成功，是「没验证成」

降级轮次单独计数，**不进通过率分子也不进分母的错误侧**。它描述的是
「这条这次没被验证」——与「这条错了」是两件事。

若降级频繁发生（例如某一轮出现 5 条以上），那不是「工具健壮了」，
而是端点在持续劣化。`[REPORT] 降级轮次` 这个数变大时，该去查端点，不是庆祝。

## 归档前提：必须晚于 `eval-session-lifecycle`

`openspec validate llm-node-timeouts --strict` 会报：

```
ℹ evaluation: Archive would refuse this delta:
  eval-contract MODIFIED failed for header "### Requirement: 工具可信性" - not found
```

**这不是本变更写错了**。`工具可信性` 这条 Requirement 是上一个变更
`eval-session-lifecycle` 用 `ADDED` 新增的，而它**尚未归档**，
所以基线 `openspec/specs/eval-contract/spec.md` 里还没有这一条
（该文件当前只有 用例集 / 判定器 / 门禁 / 已知边界 四条）。

结论：**归档顺序必须是 `eval-session-lifecycle` 先、`llm-node-timeouts` 后**。
前者 16 项已全勾，随时可归档；归档后本变更的 `--strict` 即通过。
切勿为了消掉这条 INFO 而把 `MODIFIED` 改成 `ADDED`（会造出重复 Requirement）。
