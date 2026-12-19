# Tasks

- [x] 1.1 `resolve_time.py` 加绝对月份解析（「2026 年 11 月」「11 月」，无年份取 as_of 年）
- [x] 1.2 `resolve_time.py` 加双窗口识别（「A 比 B」「A 相比 B」「A 与 B 相比」），对比窗口写 `compare_with`
- [x] 1.3 `_range()` 显式列全 7 个键（`**over` 就地写入）；`compare_with` 读取处用 `.get()`
- [x] 1.4 排除「占比 / 比例 / 比重 / 百分比」——「比」的两种用法不能混
- [x] 2.1 `dw_mysql_repository.py` 新增 `fetch_data_bounds()`（三表 MIN/MAX 取交，进程内缓存）
- [x] 2.2 `dw_mysql_repository.py` 新增 `fetch_month_rows()`（界内缺月用 MIN/MAX 看不出来，必须按月探）
- [x] 2.3 `add_extra_context.py` 判定 `compare_with` 是否整段零数据 → 写 `clarify`
- [x] 2.4 `add_extra_context.py` 有对比意图时把数据边界拼进 `scope_hint`（无对比意图不注入）
- [x] 3.1 `graph-manifest.yaml` 的 `add_extra_context.reads` 补 `time_range.compare_with`，`writes` 补 `scope_hint`/`clarify`
- [x] 4.1 新建 `tests/test_resolve_time_compare.py`（7 条）
- [x] 4.2 新建 `tests/test_data_bounds.py`（9 条）
- [x] 5.1 端到端：11月vs10月 → clarify
- [x] 5.2 端到端：本周vs上周 → 正常出数
- [x] 5.3 全量评测 36/36 不退化

## 注意

- **不新增节点**。`route_after_extra_context` 已是 `if clarify → END`，足够。
- **边界缓存无过期**：数据重灌后需重启进程。
- 双窗口任一侧解析失败即退回单窗口（不影响既有 36 条）。
- **只拦「整段零数据」，不拦「部分覆盖」**：`2026-11` 只有 11-09 起有数据，
  但它本身可比；拦了会把「11 月 vs 12 月」这种合法问句也挡掉。
- **边界查询失败一律放行**：宁可让模型答，也不要因 dw 抖动把可答问题变成 clarify。
- 单测数 179 → 195（本变更新增 16 条）。
