# Tasks

两份基线的 delta：`eval-contract`（3 处 MODIFIED）、`metric-governance`（3 处 MODIFIED）。

## 1. 写 delta

- [x] 1.1 `eval-contract`：重写「用例集」（去条数、删用例表、保留字段约束）
      ✅ 2026-12-17。删除原 C01–C13 完整用例表——那是数据不是契约，
      且 24 条新用例不在表内。改为约束 `id` / `category` / `judge` /
      `question` / `as_of` 五个必备字段与 id 全局唯一。
- [x] 1.2 `eval-contract`：重写「判定器」（五类 → 九类，按实现写准）
      ✅ 2026-12-17。按 `run_eval.py` 实现核对：`single` / `top1` /
      `one_of` / `result_set` 四类为新增。`rows` 的规则按实现写准——
      原文「以单个非数值列作字典键」不够，实现要求**恰好一个**非数值列
      （`len(dim_keys) != 1` 即 FAIL），再遍历所有数值列任一匹配即通过。
- [x] 1.3 `eval-contract`：重写「门禁」（删除「允许 1 条抖动」）
      ✅ 2026-12-17。该规则已于 2026-12-16 由 `gate-contract` 删除，
      契约与实现相反。改写为「非 known_fail 必须全过；稳定性由多轮聚合负责」，
      并留一句「该规则不得恢复」。
- [x] 1.4 `metric-governance`：重写「24 个指标的范围」（20/4 → 不写配比）
      ✅ 2026-12-17。实测 `meta.metric_info` = 24（17 启用 / 7 停用，
      停用项 `disabled_reason` 全部非空）。改为约束「停用必须带原因 + 不进向量索引」。
- [x] 1.5 `metric-governance`：重写「链式模型元数据范围」
      ✅ 2026-12-17。保留 `10 张表` / `24 个指标` 两个设计常量
      （实测 `meta.table_info` = 10），删除「20 启用 / 4 停用」。
- [x] 1.6 `metric-governance`：重写「口径变更流程」（27 条 → 不写条数）
      ✅ 2026-12-17。原任务只列了两条 MODIFIED，实际第三处也过期：
      第 101 行写「跑评测（27 条口径用例必须全过）」，而 37 条用例里
      不存在 27 条这个分组（实际 `chain` 32 + `scope` 5）。

## 2. 验收

- [x] 2.1 `openspec validate --specs`
      ✅ 9 passed, 0 failed（2026-12-17）
- [x] 2.2 `openspec validate baseline-sync`
      ✅ valid（3 条「requirement 过长」warning，不阻塞）
- [x] 2.3 grep 基线：除下列两处机制限制外，无「13 条」「总数 − 1」「允许 1 条抖动」「20 启用」「4 个停用」
      已知残留（openspec 机制所致，见 verification 第五节）：
      ① eval-contract 的 Purpose 段（非 requirement，delta 打不到）
      ② eval-contract 的场景名「五类判定可分派」（场景名变更需 REMOVED+ADDED）
      ✅ 2026-12-17。在临时副本里真跑 `openspec archive` 后再 grep 验证：
      「总数 − 1」「允许 1 条抖动」「20 启用」「4 个停用」「27 条」均 0 处，
      只剩上述两处。
- [x] 2.4 pytest 不退化
      ✅ 164 passed（干净环境，`PYTHONIOENCODING` / `PYTHONUTF8` 均为空）
- [x] 2.5 探针七条不退化
      ✅ `[check_contracts] PASS`，七条全 OK
- [x] 2.6 三条性质不退化
      ✅ 性质一 36/36、性质二 78/78（跳过 12）、性质三 PASS
      ⚠️ 此条曾因脚本自身编码 bug 无法达成：`check_properties.py:584`
      拼 SKIP 原因时含 `⊆`（U+2286），GBK 控制台下 print 抛
      `UnicodeEncodeError` 直接终止脚本，**性质三根本没跑**。
      已在本次修掉（显式 `sys.stdout.reconfigure(encoding="utf-8")`），
      修后干净环境完整跑通。

## 3. 已知限制（不修，记账）

- [x] 3.1 Purpose 段与场景名无法通过 delta 修改
      记入 `roadmap/11` 待升级项，见 verification 第五节。
- [x] 3.2 `as_of` 格式不统一
      实测 4 种取值、2 种格式；测试全过说明解析层两种都吃。
      记入 `roadmap/11`，不在本变更内改 `cases_chain.yaml`。
