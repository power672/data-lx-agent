# 评测工具 session 生命周期修复（`eval-contract`）

## Why

2026-12-29 E5 实测（`--runs 3`，41 条非 `known_fail`），三轮结果如下：

| 轮 | 通过 | ENV | 通过率 |
|---|---|---|---|
| r0 | 32/41 | 5 | 78.0% |
| r1 | 24/41 | 14 | 58.5% |
| r2 | **1/41** | **39** | **2.4%** |

根因不是模型，是评测工具自己。

### 链条

1. `run_eval.py:1165` 用**一次** `async with dw_mysql_client_manager.session_factory() as dw_session`
   覆盖整个 41×3 条用例。
2. `dw_mysql_repository` 的查询路径**没有任何 `rollback()`**（`_ensure_statement_timeout`
   只在会话首次设一次 `max_execution_time`，此后所有 `execute` 裸调）。
3. r1 的 C31 触发 `Lost connection to MySQL server during query`（`asyncmy` 2013）。
4. SQLAlchemy 随后对每条查询抛
   `PendingRollbackError: Can't reconnect until invalid transaction is rolled back`。
5. 该 session 永久坏死，**剩余 27 条 × 1~2 轮全部连锁失败**。

对照：`app/services/query_service.py:40` 有 180s 进程级总超时兜底，但评测这条路径
（`run_eval.py` 自己持有 session）**绕过了它**，所以兜底不生效。

### 为什么这条要单独记一笔：这是第三次「评测工具自身不可信」

| # | 形态 | 发现时间 |
|---|---|---|
| ① | `pytest_collects` 只 collect 不执行 | 2026-12-28 |
| ② | 探针只查形状不查内容 | 2026-12-28 |
| ③ | **评测的数据库 session 会一次性坏死，而产出是「看起来正常的数字」** | 2026-12-29 |

第 ③ 条最阴的地方在于：它**不报错**。报告照常生成、退出码照常给出、
`pass@3 = 19/41 = 46.3%` 看起来只是「一个偏低但合理的通过率」。
如果没有把三轮拆开看通过率，这次评测会以「模型退化了」的结论被引用下去。

## What Changes

### 一、session 生命周期收到「每条用例」

`async with session_factory()` 从「覆盖整个评测」改成「覆盖单条用例 + 该条的 N 轮」，
退出前**显式 `await session.rollback()`**。

**为什么「每条用例」而不是「每轮」**——先实测再定，不靠估：

```
复用 1 个 session 跑 41 次：0.062s  (1.51 ms/次)
每条新建 session 跑 41 次：0.061s  (1.50 ms/次)
```

每条新建 session 的额外开销是 **0**（连接由 SQLAlchemy 连接池复用，`AsyncSession`
只是轻量包装，建的是 session 不是 TCP 连接）。所以「123 次建连太贵」这个顾虑
在本项目**不成立**，直接用最细粒度。任务书里「若代价太高则退到每轮」的分支不触发。

**为什么要显式 `rollback()` 而不是只靠 `async with` 退出**：`async with` 退出只保证
`close()`；一个处于 `PendingRollback` 状态的连接被 close 后，状态可能随连接一起
还进池，让下一个借到它的人继续踩同一个坑。显式 rollback 让连接**干净地**还池。

### 二、`dw_mysql_repository` 加兜底

在每个查询入口用 `try / except (PendingRollbackError, DBAPIError)` 包一层：
尽力 `rollback()` 恢复，**但异常仍要上抛**。

两条禁令：

- **rollback 本身失败时不能再抛**——那时连接已真断，再抛会用一个新异常盖掉原始异常，
  让「Lost connection」变成「rollback 失败」。记 WARNING，然后按原路径上抛原始异常。
- **不在这里静默重试**——重试会把「连接断了」伪装成「查询结果异常」，
  正是本次要消灭的那类问题。

### 三、报告加自检

评测摘要加一行：若某轮 ENV 数 > 上一轮 ENV 数的 3 倍，或三轮通过率标准差 > 20pp，
打印 `⚠️ [REPORT] 本轮结果可能不可信`。**不阻断，但必须可见。**

## 为什么落既有 `eval-contract` 而不是新开基线

四问：

| 问 | 答 |
|---|---|
| 这是新的一类契约吗？ | 不是。`eval-contract` 已经规定了「结果怎么算可信」，缺的是「工具自己坏了怎么发现」 |
| 已有基线里有位置吗？ | 有。「判定器」与「门禁」两条 Requirement 都假定「输入是真的」，本变更补的是这个前提 |
| 新开会带来什么？ | 两份基线各自描述同一件事的一半，读的人要在两处拼答案 |
| 历史上有类似先例吗？ | 有。`eval-gate-split`（12-24）就是落既有基线 |

## 不做的事

- **不做**「每条查询都主动 ping 一次」的健康检查——`pool_pre_ping=True` 已经管了
  借出时探活，本次的问题是「借出去之后断了」，ping 解决不了。
- **不做**自动重跑失败用例。重跑会让「一次断连」变成「通过了」，把可观测性换成好看的数。
- **不改** `STATEMENT_TIMEOUT_MS`（60s）与 `_TOTAL_TIMEOUT`（180s）。慢查询超时
  （C10/C14/C30）是另一件事，属性能问题，不混进本变更。

## 已知未验证

- 修复只覆盖 `dw_mysql_repository`。`meta_mysql_repository` 与 ES / Qdrant 的
  session / client 生命周期**本次不动**——它们没有在实测中出事，但同样的缺陷可能潜伏。
- 「每条用例一个 session」意味着**同一轮内不同用例不再共享事务快照**。本评测全程只读、
  无跨用例事务，故无影响；但若将来加入「先写 fixture 再跑用例」的机制，这条会成为约束。
