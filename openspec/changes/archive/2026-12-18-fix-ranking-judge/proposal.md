# Proposal

## Why

C33「2026 年 11 月销售额最高的前 5 个商品，从高到低」在 2026-12-18 两次全量评测中
稳定失败（35/36）。根因不是系统答错——**数据与顺序完全正确**——而是 `ranking` 判据
按**列位置**取第 0 列当名称，而模型返回了 3 列（`product_id` 在前）。

`result_set` 判据已用「从 gold 推断数值列」解决同样的问题；`ranking` 没跟上。
本变更让两者口径一致。

**注意这不是为了让评测迁就模型**：用户问「最高的前 5 个商品」不会说"只要两列"，
系统返回多余列是合理的，判据必须容忍。

实测证据（`data-lx-agent/eval/results/20261218-143921.json`）：

| 项 | 值 |
|---|---|
| 总准确率 | 34/36（`filter_metric` 回退前的中间态） |
| C33 判定 | `第 1 名不符: 期望 瓜子0670 实际 P00670` |
| 模型实际返回 | `[{'product_id': 'P00670', 'product_name': '瓜子0670', 'sales': Decimal('80785.34')}, ...]` |
| 按类型修复后 | PASS（`名称列=['product_name'] 数值列=['sales']`） |

`P00670` 正是第 1 名商品 `瓜子0670` 的 id——**判据取错了列，不是排错了序**。

## What Changes

- `eval/run_eval.py` 的 `_judge_ranking`：列定位从「按位置」改为「按类型」
  - 每列是否为数值列，跨所有行判定（`any(_is_number(r.get(k)) for r in rows ...)`），
    与 `_judge_result_set` 的 `is_num_col` 同口径
  - 名称列 = 非数值列集合，数值列 = 数值列集合；名称在任一非数值列命中即可，
    数值在任一数值列 `_abs_close` 命中即可
  - 多余的列（如 `product_id`）直接忽略
  - **行序仍严格逐行比对**（`enumerate(expected)`）——这是 `ranking` 与 `result_set`
    的唯一语义差别，未放宽
- 新增 `tests/test_ranking_judge.py`（7 条）

## What Does Not Change

- 不改业务代码（`app/` 下一行不动）——这是评测工具的缺陷，不是系统的
- 不改评测集（`eval/cases_chain.yaml` 不动）
- 不放松顺序校验：`test_wrong_order_fails` 与 `test_wrong_order_with_extra_id_column_fails`
  是本变更的负向对照，它们必须保持红→绿的能力
- 不改任何基线 / delta（`skip_specs: true`：评测工具修复，无新需求要写进基线）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 7 条单测 | 全过 |
| 2 | 单跑 C33 | PASS |
| 3 | 全量评测 | 36/36 |
| 4 | AGENTS 单测数 | 179 |

## Risks

| 风险 | 对冲 |
|---|---|
| 按类型定位时顺手把「行序」也匹配掉，导致 `ranking` 退化成 `result_set` | ④/④' 两条负向对照专门守这个：顺序错必须 FAIL。`test_wrong_order_with_extra_id_column_fails` 覆盖「多 id 列 + 顺序错」的组合，正是本次改动最可能出错的地方 |
| 纯数字字符串（如 18 位 `order_id`）被误判成数值列 | `_is_number` 的已知陷阱：此类值 float 后只剩 15~16 位有效数字，两个不同单号会撞成同一个值。本次判定沿用既有 `_is_number`，未引入新口径；若将来 ranking 用例涉及单号列，需单独处理 |
| 多列场景下名称与数值列同时存在歧义（两个字符串列都可能是名称） | 名称「在任一非数值列命中即可」，即放宽而非收紧——只会减少误判，不会增加。代价是极端情况下可能放过一个名称出现在错误列的情况；因行序仍严格，实际影响可忽略 |
| `product_id` 若恰好全是纯数字（如 `10001`），会被判成数值列 | 当前数据是 `P00670` 形态（带字母前缀），不会触发。若数据源改动，需按上一行的 float 精度问题一并处理 |
