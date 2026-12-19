# Proposal

## Why

实测（2026-12-18）：「11 月销售额比 10 月涨了多少」→ 系统返回
nov=32,022,622.69 / oct=0.00 / growth=32,022,622.69，即"涨了 3202 万"。

真相：`dim_date` 里没有 2026-10 的任何一行（数据范围 2026-11-09~12-08），
`ads_store_month` 查 `month_key='2026-10'` 返回 `None` 而非 0 ——
**链路里没有任何东西能区分"这个窗口是 0"与"这个窗口不存在"。**

C19「本周比上周」能通过是运气：两个窗口都真实存在（W48 / W49 各 7 天），
模型自行猜对了对比对象。一旦其中一个窗口不在数据里，模型仍然会写出一条
语法正确、语义错误的 SQL。

本变更做两件事：

① 让解析层认识「A 比 B」的双窗口（`compare_with` 是既有字段，从未被实现）
② 让系统在生成 SQL **之前**判定"能不能比"——不能比就反问，不交给模型判断

## What Changes

- `resolve_time.py`：新增绝对月份解析（「2026 年 11 月」「11 月」，无年份取 as_of 年）
  与双窗口识别（「A 比 B」「A 相比 B」「A 与 B 相比」）；主窗口写 `start/end/month_key`，
  对比窗口写 `compare_with`（与 `granularity` 同格式：月 `'2026-10'`，周 `'2026-W48'`）
- `resolve_time.py` 的 `_range()`：保持「每个键显式给 None」的写法并在新字段上加默认值
  —— 它显式构造每个键，漏一个会在 `_time_section` 下标访问时 KeyError（静默失败点）
- `dw_mysql_repository.py`：新增 `fetch_data_bounds()`，一条 SQL 取 `MIN/MAX(date_id)`，
  进程内缓存（数据范围不随请求变化）
- `add_extra_context.py`：若有 `compare_with`，检查该窗口是否整段落在数据范围内；
  **只要该窗口没有任何一天有数据，就写 `clarify`**，文案含实际数据范围与可选替代。
  无论是否拦截，都把数据边界拼进 `scope_hint`
- `graph-manifest.yaml`：`add_extra_context` 的 `reads` 补 `time_range.compare_with`
  （本变更后它真读这个字段，声明变准确）
- 新增 `tests/test_resolve_time_compare.py`（4 条）与 `tests/test_data_bounds.py`（3 条）

## What Does Not Change

- **不新增节点**：走 `clarify` 即可——`route_after_extra_context` 已经是
  `if clarify → END`（`graph.py:64-71`），不需要改 `graph.py`、不需要改 manifest 的节点集合
- 不改 `generate_sql`（不把边界直接喂给模型判断——那正是本变更要避免的）
- 不改 L0/L1 字段，不改 `sse-protocol`（`clarify` 是已登记 L1 字段）
- 不改评测集；C19 的 gold SQL 不动

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 「11 月销售额比 10 月涨了多少」 | 回 clarify，文案含「没有数据」，不再返回「涨了 3202 万」 |
| 2 | 「本周销售额比上周增长了多少」 | 仍正常出数 |
| 3 | 全量评测 | 36/36 不退化（当时 37 条基线；C40 之后为 37/37，见 `AGENTS.md`） |
| 4 | 新增单测 | 16 条全过（`test_resolve_time_compare` 7 + `test_data_bounds` 9） |
| 5 | 探针七条 | 全 PASS |

## Risks

| 风险 | 对冲 |
|---|---|
| 双窗口解析误判普通问句（如「A 与 B 的销售额」不是对比） | 只识别「比 / 相比 / 与…相比」这类**显式比较词**，且要求两侧都能解析出时间窗；任一侧解析失败即退回单窗口行为（`compare_with=None`），不影响既有 36 条 |
| 边界查询给每次请求加一次 DB 往返 | 进程内缓存（数据范围是静态的）。缓存无过期：数据重灌后需重启进程，记在 tasks 里 |
| `clarify` 拦下本该能答的问句 | 只在「对比窗口**整段零数据**」时拦。部分覆盖（如 11 月只有 22 天）不拦——那属于"能比但不完整"，与"完全不能比"是两件事 |
| 加 `compare_with` 后 `_range()` 漏键 → KeyError | 专门用一条单测 ④ 守「返回 dict 含全部键」，且 `_time_section` 里改 `.get()` 安全访问 |
