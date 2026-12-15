# Proposal

## Why

`eval/run_eval.py:566` 的门禁是 `if passed < total - 1`——允许 1 条失败。
而 `roadmap/11` 记的契约是「三轮 ≥2 通过」。**这不是"未实现"，是实现与契约相反。**

后果已经出现过：2026-12-15 上午 C13 因扇出算出 788,908,743.58（正确值
42,574,003.24），**17/18 判 PASS**——真错误拿到了绿灯。

单轮运行无法分辨两件事：

- **flaky**：同一用例时对时错（模型随机性）
- **真错**：某条一直失败

现在的 `-1` 容忍把两者都放过。

## What Changes

- `--runs N`（默认 1）：连跑 N 轮
- 判定改为「N 轮中 ≥ ceil(N/2) 轮通过」——分辨 flaky 与真错
- 移除 `passed < total - 1`，改为「非 known_fail 的用例必须全过」
- **复用已有 `known_fail` 机制**（它已实现"不计准确率 + 报告单列 + 不进退出码"），
补两个字段 `known_fail_reason` / `known_fail_since`，由测试强制填写

**隔离 ≠ 忽略**：标 `known_fail: true` 必须写原因与日期（由测试强制），
且每次报告都显示它还在。

## What Does Not Change

- 不改任何用例与 gold_sql
- 不改 C07 的安全红线（失败即 exit 2）
- 不改 subset（`--only` / `--limit`）时的 SKIP 行为
- **不新增 `eval/quarantine.yaml`**——`known_fail` 已覆盖其全部行为，
再建一套就是同一件事两个机制（`retire-changelog` 那类问题的重演）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `--runs 1` 默认行为 | 与现在一致（除门禁更严） |
| 2 | `--runs 3` 跑三轮 | 每轮独立输出，最终按 ≥2 聚合 |
| 3 | 构造 flaky（先错后对） | 判 PASS 且标记 flaky |
| 4 | 构造稳定失败 | 判 FAIL，exit 1 |
| 5 | C13 设 known_fail: true | 不计准确率；报告含 `known_fail x/1` 一行（x ∈ {0,1}） |
| 5b | C13 缺 reason 或 since | `test_known_fail_has_reason` FAIL |
| 6 | 移除 `total - 1` | 用**一条临时新增、未隔离**的失败用例验证 exit 1；不能用 C13（它在 known_fail 里，不进 total） |
| 7 | pytest / 探针 | 不退化 |
| 8 | 裸跑 `python eval/run_eval.py`（不带 --file） | 加载 18 条，不是 26 条 |

> 第 5 条不写死结果：C13 是 flaky，可能通过。**写死 `0/1` 会让「恰好答对」的那次误判。**

## Risks

| 风险 | 对冲 |
|---|---|
| 三次运行耗时 ×3（约 13 分钟） | 日常 `--runs 1`，归档前 `--runs 3` |
| 更严的门禁会让 flaky 用例频繁阻断 | 靠 `known_fail` 标记隔离，且必须写原因与日期（测试强制）。`--file` 默认值已改指向 `cases_chain.yaml`（见 3.4），避免裸跑时对已作废的 26 条用例做硬校验 |
| C13 标 known_fail 后不再阻断门禁 | 报告里每次打印；且 `SEMANTIC-GAP-TAIL` 的 D3 观测它是否消失 |

## 关于 C13 的处置

C13「今年销售额」时对时错：模型有时生成 `JOIN dim_date ON month_key`
（扇出，已被 `fanout_guard` 拦下，表现为"被拒"），有时生成正确写法。

**它属于 flaky，故设 `known_fail: true`**，并补：

- `known_fail_reason: 生成侧不稳定，偶尔生成 JOIN dim_date ON month_key（扇出，已被 fanout_guard 拦）`
- `known_fail_since: "2026-12-15"`

**但不应永久隔离**：`SEMANTIC-GAP-TAIL` 的 D3（连续 10 次观测）
就是看它是否消失；消失后应把 `known_fail` 改回 false。
