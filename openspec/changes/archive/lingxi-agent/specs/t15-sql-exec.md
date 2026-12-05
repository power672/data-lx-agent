# T15 · SQL 生成执行层

## 目标

实现 SQL 生成、校验、纠错、执行四节点，落地约束 L3（SQL 只读）与 L4（重试上限）。

## 交付物

### 1. `app/agent/nodes/generate_sql.py`

LLM 生成 SQL（`StrOutputParser`，5 输入变量：query/table_infos/metric_infos/date_info/db_info），`yaml.dump` 序列化。

### 2. `app/agent/nodes/validate_sql.py`

- `dw_mysql_repository.validate_sql(sql)`（`EXPLAIN`）
- 成功返回 `{"error": None}`，失败返回 `{"error": str(e)}`（不 raise）

### 3. `app/agent/nodes/correct_sql.py`（约束 L4 核心）

- 入口检查 `retry_count >= 3` → `raise RuntimeError` 终止（超过重试上限）
- LLM 修正 SQL（7 输入变量，含 sql + error）
- 返回 `{"sql": corrected, "retry_count": retry_count + 1}`

### 4. `app/agent/nodes/execute_sql.py`（约束 L3 核心）

- 只读白名单拦截：先去除 SQL 注释，再 `re.match(r'^\s*(SELECT|WITH)', sql, re.IGNORECASE)`，不匹配则 raise
- 通过后 `dw_mysql_repository.execute_sql(sql)`，`writer({"result": result})`

### 5. repository 扩展

- `dw_mysql_repository.validate_sql(sql)`：`execute(text(f"explain {sql}"))`
- `dw_mysql_repository.execute_sql(sql)`：返回 `[dict(row) for row in result.mappings()]`

## 关键约束

- **约束 L3**：execute 前白名单拦截，去注释后再正则校验，拦截一切非 SELECT/WITH
- **约束 L4**：correct_sql 累加 retry_count，≥3 抛异常终止

## 验收标准

- [ ] validate_sql 用 EXPLAIN，不真正执行
- [ ] execute_sql 白名单拦截非 SELECT（含注释干扰场景）
- [ ] correct_sql 累加 retry_count，≥3 抛异常
- [ ] 白名单 + 去注释逻辑有单测覆盖
- [ ] execute_sql 返回 list[dict]
