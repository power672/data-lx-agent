# 评测失败归因（--retry-fail）

## Why

评测报 FAIL 时，人拿到的是**一个结论**，而不是**一个证据**。要决定「修代码 / 重跑一次 / 查环境」，得自己去翻 `eval/results/*.json` 和 `logs/app.log`，而这一步是纯手工的。

已经发生过 4 次，每一次都得人工判断属于哪种情况：

| 用例 | 现象 | 实际归因 | 人工判断依据 |
| --- | --- | --- | --- |
| C44 | `CAST(... AS DECIMAL)` 截断，0.26 偏差 | A 真回归（口径写错） | 看 SQL 与 gold 的差异 |
| C31 | 选错表 | B LLM 写法随机 | 重跑一次就换了个表 |
| C35 | 兜零回归 | A 真回归（默认值被改掉） | 看代码改动 |
| C06 | 把「店不存在」兜成 0 | A 真回归（语义丢了） | 看结果语义 |

三种情况的处置完全不同：

- **A 真回归**：代码/口径错了，必须改代码。不改就会一直红。
- **B LLM 写法随机**：模型这次恰好写了另一种等价（或不等价）的 SQL。改代码没用，得看是提示词问题还是用例本身对写法过敏。
- **C 环境/数据抖动**：同一条 SQL 两次跑出不同结果。代码没问题，是连接、超时、或底层数据变了。

问题在于：**这三种在报告里长得一模一样**，都是 `FAIL`。区分成本全落在人身上，而人区分靠的是"再跑一次看看"——这件事本来可以自动做。

## What Changes

给 `eval/run_eval.py` 加 `--retry-fail N`（默认 `0`）：

- **仅当某用例 FAIL**，重跑它，把两次的 `sql` 与 `actual` 做比对，给出倾向：
  - `sql_same` 且 `result_same` → `same`（疑似 A 真回归：稳定地错）
  - `sql_same` 但结果不同 → `env`（疑似 C 环境/数据抖动：同 SQL 不同结果）
  - SQL 不同 → `llm_variance`（疑似 B LLM 随机）
- 终端多打一行 `↳ 重跑判定：<verdict>（<reason>；<疑似…>）⚠️ 仅作提示，本用例仍计 FAIL`。
- 判定结果写进 record 的 `triage` 字段，进 JSON，多轮聚合时透传。

### 关键约束：不改变判定

**重跑只提供证据，不改变判定。** 具体是：

- `passed` 一律取**第一次**的结果。重跑通过了也仍计 FAIL。
- `passed` 计数、`exit code`、门禁行为与不加本参数时**完全一致**。
- 默认 `0`（不重跑），所以默认路径下现有行为零变化。

这条约束不是谨慎，是必须：如果重跑通过就改判 PASS，那这个参数就成了"多跑几次总能过"的后门，门禁会直接失效。

### 为什么默认关

全量 42 条约 15 分钟。若撞上多条 FAIL，开到 `1` 最坏翻倍到 30 分钟。归因是**排查时**才需要的信息，不是每次跑都要付的代价。

## 为什么不自动判断

代码只给 `same` / `env` / `llm_variance` 三种倾向和一句 why，**不给结论**。原因是反例都是现成的：

- 非确定性 SQL（`ORDER BY rand()`、未排序的 `LIMIT`）会给出「同一结果、不同 SQL 文本」→ 被误判成 `llm_variance`。
- 连接失败时两次 `sql` 都是 `None` → 归一化后都是 `''`，会被算成 `sql_same`。

所以文案一律用「疑似」，且 `_triage_verdict` 只做纯字符串/结果集比对，不调模型、不读配置、不看用例的 `known_fail`。**它不知道什么是"对的"**，它只知道"两次一样不一样"。

## 与已知的边界

`_judge_result_set(expected, actual)` 的两个参数形态不对称：`expected` 要求 `list[tuple]`（按下标 `r[i]` 取列），`actual` 是 `list[dict]`（按 `.values()` 插入序）。这里两次都是模型输出（dict 行），所以把第一次转成 tuple 序列充当 `expected`。转置后「数值列」由第一次的实际类型推断——两次都是同一张表的同一批列，差异只体现在值上，那正是要看的。

「两次都没有结果集」**不**判成 `same`：判 `same` 会把人往"口径改错"引偏，而两次都空说明两次都在图/执行层就断了，最可能是环境。故 `result_same` 取 `False`，落到 `env`。

## Impact

- `data-lx-agent/eval/run_eval.py`：+`import re`、+失败归因段（`_normalize_sql` / `_triage_verdict` / `_VERDICT_HINTS` / `_triage_line`）、`run_once` 加 `retry_fail` 参数与重跑、`_aggregate` 透传 `triage`、`_print_report` 打 `triage` 行、`run_eval` 与 `main` 加参数。
- `data-lx-agent/tests/test_eval_retry.py`：新增 4 条（3 条三分类 + 1 条反证「`retry_fail=0` 时完全不重跑」）。
- 不改 `app/` 下任何代码；不改评测用例；不改门禁语义。
- 归档影响：`skip_specs: true`，无 spec delta。
