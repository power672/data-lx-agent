# Tasks

## 1. 技术栈

- [x] 1.1 uv add sqlglot，pyproject.toml 与 uv.lock 更新
- [x] 1.2 openspec/config.yaml 技术栈清单追加 sqlglot
- [x] 1.3 openspec/project.md 约束 B 表追加一行

## 2. AST 守卫

- [x] 2.1 新建 app/agent/sql_guard.py：parse_sql / assert_single_statement / assert_readonly / assert_no_cartesian / ensure_limit
- [x] 2.2 validate_sql 接入完整 AST 校验（位于 REFUSE 之后、EXPLAIN 之前）
- [x] 2.3 execute_sql 增加 1b 复检（含 assert_single_statement，防 parse_sql 只取第一条）
- [x] 2.4 解析失败抛 GuardError，不降级放行
- [x] 2.5 assert_no_dangerous_functions：SLEEP/BENCHMARK/LOAD_FILE/GET_LOCK/RELEASE_LOCK/MASTER_POS_WAIT/SYS_EXEC/SYS_EVAL/UPDATEXML/EXTRACTVALUE 黑名单，两个节点各加一步

## 3. LIMIT 与笛卡尔积

- [x] 3.1 ensure_limit(ast, 1000)：无 LIMIT 且非纯聚合时追加
- [x] 3.2 assert_no_cartesian：无 ON 且无 USING 一律拒绝

## 4. 超时

- [x] 4.1 dw 仓储 SET SESSION max_execution_time = 30000
- [x] 4.2 超时异常映射为 error 事件（实测 3024）

## 5. 测试与验收

- [x] 5.1 tests/test_sql_guard.py：19 条单测
- [x] 5.2 pyproject 加 [tool.pytest.ini_options]，两种跑法结果一致
- [x] 5.3 13 条护栏不退化
- [x] 5.4 8 条验收逐条通过
- [x] 5.5 六条契约探针 PASS