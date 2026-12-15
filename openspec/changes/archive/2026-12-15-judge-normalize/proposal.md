# Proposal

## Why

2026-12-15 全量 `--runs 3` 跑出 C01 是 flaky（2/3）：

期望：('长沙老城区店', 435322.45)
实际：('S00066', 435322.45)

同一家门店、同一金额、同一顺序，只是模型返回门店编号而非名称。
判据 `ranking` 按名称逐项比对，看到编号就判 FAIL。

**这不是模型答错，是判据只认一种写法。**

与 2026-12-15 修过的 `_normalize` 是同一类错误：那次按列名比对，
sqlglot 回写导致 `ROUND(x,2)` 与 `ROUND(x, 2)` 判不等。
（那次修的是 `scripts/check_properties.py:161` 的 `_normalize`，
不在 `eval/run_eval.py` 里——读者不必在本文件里找）
**判据绑定了会变的表面标识，而不是语义。**

## What Changes

- `eval/run_eval.py` 增加值归一化：比较前把门店编号换成门店名称
- 归一化在 `_judge` 分派之前统一执行（对 `expected` 与 `actual` 都做）
- 映射来自 `dim_store`（store_id → store_name），读一次缓存
- `known_fail` 增加 `known_fail_review_by` 字段，到期未复核时报告打印警告

## What Does Not Change

- 不改任何用例、gold_sql、期望值
- 不改 judge 的分派逻辑与容差
- 不改门禁
- 不处理门店以外的维度归一化（品类、城市等）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `--runs 3 --only C01` | 记录归一化前后轮次，两者都贴 |
| 2 | `--only C08`（比品类名，无编号） | 结果不变 |
| 3 | **阳性对照**：实际返回**错误门店**的编号 | 仍 FAIL（归一化不掩盖错误） |
| 4 | C13 的 review_by **临时**设为昨天（验完改回 2027-03-15） | 报告打印到期警告 |
| 5 | known_fail 缺 review_by | `test_known_fail_reason` FAIL |
| 6 | pytest / 探针 | 不退化 |

## Risks

| 风险 | 对冲 |
|---|---|
| 归一化把错的门店也判对 | 验收第 3 条是这个风险的正面拦截 |
| dim_store 读取失败导致归一化失效 | 失败时不归一化并打 WARNING，**不静默当成"没有编号"** |
| 归一化掩盖了"模型该返回名称却返回编号"这个质量问题 | 这是**表示层**问题，不该由测试判据承担；若要管，应加单独的断言（本变更不做） |
