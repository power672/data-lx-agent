# 验收结论：grain-metadata

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-15 |
| 范围 | 粒度与唯一键声明、静态扇出检测、接入 validate_sql |
| 输入 | `conf/grain.yaml`（14 表）、17 条 gold_sql |

## 一、为什么放配置文件而非 meta 表

`meta_knowledge_service.build()` 每次 `truncate_all()` 后从
information_schema 重建 `column_info`。人手标注会被清空。

**配置文件是声明，数据库表是缓存。**

## 二、判定逻辑

对 SQL 的每个 JOIN：

- 右表未在 `grain.yaml` 声明 → 警告（未知不等于安全）
- 连接键 ⊄ 右表 `unique` → 警告（含复合键只匹配部分的情况）
- 连接键 ⊇ 右表 `unique` → 放行

## 三、验证结果

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | 17 条 gold_sql | 0 警告 | 0 警告。detect_fanout 本身未变，接入 validate_sql 后重跑仍为 0——该次重跑证明的是"接入未意外影响判定"，不是"独立验证"。 |
| 2 | C13 形态（JOIN dim_date ON month_key） | 报扇出 | 报，点名 dim_date 与 date_id |
| 3 | JOIN dim_product ON category_l1 | 报扇出 | 报 |
| 4 | 未声明表 | 报扇出 | 报 |
| 5 | 错误 SQL 走 validate_sql | 被拒，未走到 EXPLAIN | 被拒，`_FakeRepo.calls == 0` 可证（被拦时未走到 EXPLAIN） |
| 6 | 全量评测 | 记录 | **18/18** |
| 7 | pytest / 探针 / 自检 | 不退化 | 119 / PASS / PASS |

## 四、18/18 不构成"扇出已被解决"的证据

**必须写清**：本轮评测 18/18，说明**没有误杀**，但**扇出拦截在真实链路里一次都没触发**——
模型这次每条 SQL 都是正确写法。

因此：

- **有效性**的证据是 `test_fanout_sql_is_rejected` + 阳性对照（关掉判定即 FAIL）
- **零误杀**的证据是 17 条 gold_sql 全跑
- **18/18 只能证明"加了检测没把系统搞坏"**

**不要把它读成"扇出问题解决了"。**

## 五、已知限制

1. **拦截未被真实流量验证**：需要模型实际生成扇出 SQL 才会触发。
观测手段：日志里 `扇出检测拦截` 一行；建议在 `SEMANTIC-GAP-TAIL` 的 D3
（连续 10 次评测观测）里一并统计触发次数。
2. **grain.yaml 与 dw 漂移**：由 `test_unique_matches_db` 守；
dw 新增表未声明时 `test_all_dw_tables_declared` 会 FAIL。
3. **误杀风险**：新增用例若带非唯一键 JOIN，会被拦。这是设计意图，
但要在新增用例时同步声明 grain（若确实是合法聚合）。
4. **不处理 `WHERE` 子查询里的扇出**：当前只查 `JOIN`。
相关子查询 `WHERE x = (SELECT ...)` 的放大未覆盖。
例如 `WHERE x = (SELECT SUM(..) FROM t2 WHERE t2.k = t1.k)`，
这类放大完全检测不到——它没有 JOIN 可查。

## 结论

通过。扇出检测已接入且零误杀；拦截能力由单元测试证明，
真实触发待观测。
