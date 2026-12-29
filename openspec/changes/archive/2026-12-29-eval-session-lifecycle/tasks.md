# 任务清单 · 评测工具 session 生命周期修复

## 一、修 session 生命周期

- [x] 1.1 `run_eval.py`：把「一次 `async with session_factory()` 覆盖整个评测」
      改成「每条用例一个 session + 该条的 N 轮」
- [x] 1.2 每条用例结束时、`async with` 退出前显式 `await session.rollback()`
- [x] 1.3 `context` 的构造随之调整（`DWMysqlRepository` 绑定的是 session，
      换 session 就得重建 context）；`MetaMysqlRepository` 同步处理
- [x] 1.4 `_load_store_map` 只在开头跑一次，结果落模块级缓存，不随 session 重建而重跑

## 二、repository 兜底

- [x] 2.1 `dw_mysql_repository` 的查询入口（`execute_sql` / `fetch_store_ids` /
      `validate_sql` / `fetch_data_bounds` / `fetch_month_rows` / `get_column_values`）
      统一包 `try / except (PendingRollbackError, DBAPIError)`
- [x] 2.2 捕获后尽力 `await session.rollback()`，然后 `raise` 原始异常
- [x] 2.3 rollback 自身失败时：记 WARNING，**不抛**，让原始异常照原路径上抛
- [x] 2.4 不加任何自动重试

## 三、报告自检

- [x] 3.1 `_print_capability_report` 或 `_print_report` 增加可信度自检：
      某轮 ENV 数 > 上一轮 3 倍，或各轮通过率标准差 > 20pp
- [x] 3.2 命中时打印 `⚠️ [REPORT] 本轮结果可能不可信`，**不阻断退出码**

## 四、验收

- [x] 4.1 **反证 · 模拟连接断开**：monkeypatch 让第 K 条查询抛 `Lost connection`，断言
      - 第 K 条记为 ENV 失败
      - 第 K+1 条仍能正常查询并给出结果
      - 整轮不被连锁拖垮
- [x] 4.2 单测 2 条：rollback 被调用 / 断连后下一条仍能跑
- [x] 4.3 全量 `--runs 3` 重跑：各轮 ENV 数不随轮次递增，通过率不再崩塌
- [x] 4.4 `check_contracts.py` 八条探针 PASS

## 五、文档

- [x] 5.1 `roadmap/11` 加待升级项「评测工具自身的可靠性没有守护」
- [x] 5.2 `TEMP-work-plan` 的 E5 条目补一句「本次实测的 r2 崩塌是工具缺陷，已由
      `eval-session-lifecycle` 修复」

## 验收说明：本轮不追求 `pass^3 > 0`

修复的目标是**让评测工具不再产出不可信的数**，不是让通过率变好看。
重跑后若 `pass^3` 仍然很低，那是模型/产品的真实水平，照实记——不得为了让数好看
而调整判据、剔除用例或放宽口径。

**为什么验收看「三轮 ENV 是否同量级」而不是「pass^3 是否达标」**：
前者能直接证明工具已修好；后者混淆了「工具好了」与「模型强了」两件事，
而 E5 的全部意义正是把这两件事分开。
