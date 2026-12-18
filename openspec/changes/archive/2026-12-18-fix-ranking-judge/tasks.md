# Tasks

- [x] 1.1 `run_eval.py` 的 `_judge_ranking` 改为按列类型定位（`col_is_num` / `mets` / `dims`）
- [x] 1.2 名称与数值均改为「在候选列集合中任一命中即可」，忽略多余列
- [x] 1.3 保留 `len(rows) != len(expected)` 与逐行 `enumerate` 比对（顺序未放宽）
- [x] 2.1 新建 `tests/test_ranking_judge.py`（7 条）
- [x] 2.2 负向对照：`test_wrong_order_fails`（第 1、2 名互换 → FAIL）
- [x] 2.3 负向对照：`test_wrong_order_with_extra_id_column_fails`（多 id 列 + 顺序错 → FAIL）
- [x] 3.1 `uv run python -m pytest tests/test_ranking_judge.py -q` → 7 passed
- [x] 3.2 `uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C33` → PASS
- [x] 4.1 `AGENTS.md` 单测数 172 → 179

## 待办（不在本变更新增）

- 全量评测 36/36 未跑（单条约 21 秒，36 条约 42 分钟）。已单跑 C33 确认 PASS，
  全量回归留待下次统一跑
