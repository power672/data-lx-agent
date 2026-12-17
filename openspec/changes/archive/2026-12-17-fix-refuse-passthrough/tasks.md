# Tasks

修 `inject_scope` 的 REFUSE 哨兵穿透 + 3 条单测。不改其它节点、不改基线。

## 1. 修哨兵

- [x] 1.1 `inject_scope`：REFUSE 哨兵短路
      位置：`sql = state.get("sql") or ""` 之后、`store_ids = ...` 之前（第 86→96 行）。
      **必须在 `if not store_ids` 之前**：store_ids 为空时「模型主动拒绝」
      仍是更准确的原因，不该报「未解析辖域」。

## 2. 测试

- [x] 2.1 `tests/test_inject_scope_refuse.py` 3 条
      ① `test_refuse_sentinel_passes_through`：REFUSE 原样返回，无 fatal_error
      ② `test_refuse_case_insensitive_and_whitespace`：`"  refuse  "` 同样放行
      ③ `test_refuse_wins_over_missing_store_ids`：`store_ids: []` 时仍放行

- [x] 2.2 反向验证：把哨兵挪到 `if not store_ids` 之后，确认测试会红
      实测结果与预期不同——见 verification 第三节，三条全红而非只有 ③。

## 3. 验证

- [x] 3.1 全量单测 164 → 167
- [x] 3.2 真实链路对照（改前 / 改后 error 帧原文）
      真实 HTTP 上该 query 返回正常 result（模型这次没输出 REFUSE），
      故改用「真实图 + 真实 QueryService + 只固定 generate_sql 输出」的方式对照。
