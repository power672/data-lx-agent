# 任务：评测失败归因（--retry-fail）

## 一、代码（`data-lx-agent/eval/run_eval.py`）

- [x] 加 `import re`（原文件没有）
- [x] 加 `_normalize_sql(sql)`：去首尾空白 + 连续空白压单空格。**不做大小写折叠、不做等价重写**——只差大小写或注释仍是「LLM 写了两遍不一样的」，属于要看见的差异
- [x] 加 `_triage_verdict(sql_a, actual_a, sql_b, actual_b) -> dict`：纯函数，返回 `dict(sql_same, result_same, verdict, reason)`
  - `sql_same` 且 `result_same` → `same`
  - `sql_same` 且 `!result_same` → `env`
  - `!sql_same` → `llm_variance`
  - 边界「两次都没有结果集」→ 落到 `env`（不是 `same`，理由见 proposal「与已知的边界」）
  - 边界「一次有结果一次为空」→ 落到 `env`
- [x] 加 `_VERDICT_HINTS` / `_triage_line(triage)`：终端一行文案，含「仅作提示，本用例仍计 FAIL」
- [x] `run_once(...)` 加 `retry_fail=0` 参数；`if not rec['passed'] and retry_fail > 0:` 才重跑
- [x] `passed` 取**第一次**的结果（`rec` 不复写），重跑结果只写进 `rec['triage']`
- [x] 重跑异常不中断主流程：`continue` 到下一次 attempt，并打印「判定证据不足」
- [x] 只取第一次重跑作代表（`break`）：多轮重跑时后续结果不覆盖结论
- [x] `_aggregate` 透传 `triage`：多轮时取第一个带 `triage` 的轮次
- [x] `_print_report` 失败明细打 `triage` 行；若重跑那次 PASS，额外提示「本用例不稳定，判定仍按第一次的 FAIL 计」
- [x] `run_eval(...)` 加 `retry_fail=0` 并传给 `run_once`
- [x] `main()` 加 `--retry-fail`，`type=int, default=0`，帮助文本写明「不改变判定」

## 二、测试（`data-lx-agent/tests/test_eval_retry.py`，5 条）

- [x] ① `sql_same` + `result_same` → `verdict == "same"`（含「只差空白仍算同一条」）
- [x] ② `sql_same` + result 不同 → `verdict == "env"`（含「两次都空 → env 而非 same」）
- [x] ③ sql 不同 → `verdict == "llm_variance"`（含「结果相同也判 llm_variance」）
- [x] ④ **反证**：`retry_fail=0` 时完全不重跑（计数桩证明 `_run_case` 只被调一次）；
      `retry_fail=1` 时调两次，且第二次 PASS 也不改判
- [x] ⑤ 第一次是执行错误/超时 → `exec_error` 标记为真、`verdict` 仍是 `llm_variance`

④ 是关键：不加这条，无法证明「默认不改变行为」。三条正向测试只证明「重跑时判得对」，不证明「不重跑时一次都不多跑」。

⑤ 来自全量实测：`llm_variance` 混着两种病（C43 多输出一列 / C30 超时），标记出来但不改判定。

## 三、验收

- [x] `pytest tests/ -q` → 253 passed（248 + 5）
- [x] `--only C44 --retry-fail 1` 真实跑一次，贴出 FAIL + 重跑记录
  - C44 / C31 / C35 / C06 与 8 条对写法最敏感的用例（`rows` / `ranking` /
    `result_set`）单跑**全部 PASS**，单跑抓不到 FAIL。
  - **改跑全量抓到 2 条真实 FAIL**（`--retry-fail 1`，18m34s，39/41）：
    - `C30`：`maximum statement execution time exceeded`（109s 超时）
    - `C43`：`列数不同: 期望 7 实际 8`（模型多输出「组内店数」列）
    - 两条均判 `llm_variance`，且**重跑那次都 PASS 了，判定仍按第一次的 FAIL 计**
      —— 这是「不改变判定」在真实路径上的实证（不只是桩）。
  - 顺带证明：C30/C43 单跑 PASS、全量 FAIL，说明这两条的 FAIL 与本次改动无关，
    是既有的写法随机/超时（归因给出的 `llm_variance` 与这个判断一致）。
- [x] 八条探针 PASS
- [x] `--help` 里含「不改变判定」

## 不做

- 不自动改判：重跑通过仍计 FAIL。
- 不调模型、不读配置、不看 `known_fail`：`_triage_verdict` 只做字符串与结果集比对，它不知道什么是「对的」。
- 不动门禁语义：`passed` 计数、exit code、C07 必须过、非 known_fail 必须全过，全部不变。
- 不改 `app/` 下任何代码。
- 不给 `same` 之外的 verdict 加重跑次数自适应（如 env 时多跑几次求多数）——那是另一个问题，且会让时长不可预期。

## 留给 Owner 的决定

1. **要不要把 `triage` 也写进门禁判定？** 现在的取向是不写。理由：`same` 也可能只是「稳定地错在环境」——比如连接池配置一致地错，那会稳定地出同一个错结果。一旦让 triage 参与判定，就需要为三种 verdict 各定义一套门禁规则，规则本身的正确性又需要验证。当前只把它当**给人看的证据**。
2. **`--retry-fail` 要不要默认开 1？** 现在默认 0。默认开的话，排查时省一步，代价是全量最坏从 15 分钟到 30 分钟。倾向保持 0：归因是排查动作，不是常规动作。

3. **`llm_variance` 里有两种完全不同的病，要不要分开？** 本次全量实测（2026-12-25，39/41）抓到两条，都判 `llm_variance`，但性质不同：
   - `C43`：第一次多输出了一列「组内店数」（`期望 7 实际 8`），重跑换了写法就 6 行完全匹配。这是纯粹的「写法抖动」。
   - `C30`：第一次 SQL 用 `p.sku` 关联 109s **超时**，重跑改用 `f.product_id` 后 18s 通过。SQL 确实不同，但那不同的后果是**性能差一个量级**。

   第二种归到「LLM 随机写法」会让人以为「重跑就好、不用管」，而实际上它指向一个真问题：**同一语义的两种写法，有一种会超时**。要不要在 verdict 之外附一句「重跑 detail 是否含超时/执行错误」，让这两种可区分？倾向加——成本只是一个字符串判断，收益是不把性能陷阱混进写法抖动的噪声里。
