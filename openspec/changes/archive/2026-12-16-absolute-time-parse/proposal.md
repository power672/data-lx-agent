# Proposal: absolute-time-parse

## Why

C26（坪效）五轮里两轮返回 NULL。根因不是口径，是日期写给错了：

```sql
WHERE date_id >= '2026-11-01' AND date_id < '2026-12-01'
-- MySQL: CAST('2026-11-01' AS UNSIGNED) = 2026
-- 实际:  date_id >= 2026 AND date_id < 2026  → 恒假 → 0 行
```

`date_id` 是 INT（yyyyMMdd），但生成侧不知道该写 `20261101`。

**根因链**：`resolve_time.TIME_WORDS` 只有 11 个相对词 →
"2026 年 11 月"（绝对时间）不命中 → `add_extra_context._time_section`
整段不出现 → 模型拿不到任何日期写法示例 → 自己编。

元数据里补过类型说明，但补的是否定式约束（"不得写成日期字符串"），
缺的是**正向模板**。

## What Changes

- `add_extra_context._time_section` 改为**始终输出**（不再只在命中时）
- 输出「日期写法模板」：`date_id` / `month_key` / `week_key` 各自的类型与示例
- 命中 `time_range` 时，额外给出该范围的具体值

**注意：不猜范围。** 用户问「2026 年 11 月」时 `as_of` 是 12-09，
从 `as_of` 推范围会推成 12 月——错得比不推更糟。

## What Does Not Change

- 不改 `resolve_time` 的词表（那是后续 A 步）
- 不改 SQL 生成逻辑
- 不改 29 条用例

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 日志/prompt 里能看到日期写法模板 | 三种 key 各有示例 |
| 2 | C26 五轮 | 5/5 通过，无 flaky |
| 3 | 相对时间（"上周"） | 仍给出具体范围，且模板也在 |
| 4 | 29 条全量 `--runs 3` | 不退化 |
| 5 | pytest / 探针 | 不退化 |

## Risks

| 风险 | 对冲 |
|---|---|
| 模板变长，prompt 膨胀 | 控制在 8 行内 |
| 模型仍写字符串 | 第 2 条验收盯 C26 五轮 |
| 与 `resolve_time` 的具体范围冲突 | 模板给"怎么写"，范围给"写什么"，分层不重叠 |
