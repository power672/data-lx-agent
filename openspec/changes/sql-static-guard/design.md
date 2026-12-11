# 设计：sql-static-guard

## 1. 三条规则的最后处置：只保留函数黑名单

初版 tasks.md 曾列出 G5（into/locks）、G6（函数黑名单）、G7（表白名单）三条规则。
最终处置：**G6 保留并实现，G5 / G7 不做**。依据是只读账号的权限边界实测（2026-12-11）：

```
GRANT USAGE ON *.* TO dw_reader@%
GRANT SELECT ON dw.* TO dw_reader@%
```

| 攻击面 | 现状 |
|---|---|
| SELECT * FROM mysql.user | 数据库拒绝（dw_reader 无 mysql.* 权限），G7 不必再做 |
| LOAD_FILE('/etc/passwd') | 数据库拒绝（无 FILE 权限）+ 函数黑名单双重拦截 |
| FOR UPDATE | 未被权限或超时拦截（SELECT 权限即可加锁读，毫秒级返回）。已知缺口，风险低（dw 无并发写），移交独立变更评估 |
| SLEEP(120) | 原为无拦截（max_execution_time 不统计 SLEEP）；已由函数黑名单关闭 |

G7（表白名单）不做：`mysql.*` 已被数据库权限挡住，再加一层等于重复防护，
且对合法查询有误伤风险（跨库合法视图）。

初版 design 曾把 FOR UPDATE 与 SLEEP 都写成「已被覆盖」，其中 SLEEP 与 §2 自相矛盾，
FOR UPDATE 与权限事实不符。已按实测更正。SLEEP 因违反「查询超时」契约（超过 30 秒须中止）
而补做拦截；FOR UPDATE 仍为已知缺口。

## 2. max_execution_time 对 SLEEP 不生效

实测：SLEEP(10) 配 3 秒超时，3.0 秒返回 (1,)，不抛异常。
max_execution_time 只统计执行阶段，SLEEP 不计入。

因此超时验证不能拿 SLEEP 当样本，改用 5.4M 行自连接的真空查询（实测 30.08 秒 / 3024）。

## 3. 注入两级守门的理由

- 1a 正则预筛（execute_sql）：便宜，挡明显非 SELECT
- 1b AST 校验（execute_sql 复检 + validate_sql 完整校验）：真正判据

validate_sql 做完整校验并改写 LIMIT；execute_sql 保留轻量复检，
是为了满足铁律 A2（不可跳过 validate_sql 直接执行）——有人绕过校验时仍有最后一道。

## 4. tasks.md 曾与 proposal 漂移

初版 tasks.md 在沟通截断时由实现方自行补写，引入了本次未计划的 G1–G7、
check_readonly 接口、以及"手工修改 sql-security 基线"等条目。
已按 proposal 与 specs 重写。

注：基线不需要手工修改——delta 会在 openspec archive 时自动合并。

## 5. 函数黑名单覆盖范围

G6 已实现，`_DANGEROUS_FUNCS` 共 10 个：SLEEP / BENCHMARK / LOAD_FILE / GET_LOCK /
RELEASE_LOCK / MASTER_POS_WAIT / SYS_EXEC / SYS_EVAL / UPDATEXML / EXTRACTVALUE。

取函数名要分两条路：sqlglot 对内置函数给专用节点（用 `sql_name()`），
其余走 `exp.Anonymous`（函数名在 `.this` 字符串里）。只判断其中一种会整片漏掉——
实测 `SLEEP`、`LOAD_FILE`、`BENCHMARK` 全是 `Anonymous`，`SUM`、`COUNT` 是专用节点。

## 6. 已知限制（本次变更不修）

### 6.1 C02 慢查询（约 25 秒）

C02 生成的 SQL 未把 category_l1 条件下推到 fact_order_line，
走 idx_date_store 扫全月 181,619 行再回表，实测 24~30 秒。

这是生成侧问题，加索引无法解决（SQL 里没有该过滤条件）。
超时阈值由 30 秒上调至 60 秒，是为了不误杀这条合法查询；
慢查询本身未修，移交独立变更（生成侧谓词下推）。

### 6.2 门禁允许 1 条失败，掩盖 flaky

门禁阈值 passed >= total - 1，因此 12/13 也会 PASS。
一条不稳定的用例可被永久掩盖，只会在某次评测里安静掉一条。
契约要求「单条三轮 ≥2 通过」，当前 run_eval 单轮运行未实现。
移交评测机制改造。