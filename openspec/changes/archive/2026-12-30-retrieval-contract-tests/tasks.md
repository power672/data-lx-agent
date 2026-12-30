# 任务清单

## 一、新建测试文件（`data-lx-agent/tests/test_retrieval_contract.py`）

- [x] 纯假件：`_FakeWriter` / `_FakeRuntime` / `_FakeLlm` / `_FakeEmbedding` /
      `_ExplodingSearchRepo` / `_FixedSearchRepo` / `_PerCallSearchRepo`
- [x] `_capture_warnings()`：在 `from app.core.log import logger` 之后
      `loguru_logger.add(..., level="WARNING")` + `finally remove`（先挂先炸：`logger.remove()` 发生在 import 时）
- [x] A/B/C 三组 helper 与 `_short_circuit_prompts`（只对 import 了 `PromptTemplate` 的模块 patch）
- [x] 自包含图假件：`_ScriptedLLM` / `_MockEmbedding` / `_MockQdrant` / `_MockMeta` /
      `_MockDW` / `_ORG_ROWS` / `_graph_context` / `_graph_state`

## 二、A 组 · 融合规则 [L1]（5 条）

- [x] `test_field_dedup_keeps_first_arrival`
- [x] `test_field_examples_union_without_duplicates`
- [x] `test_metric_dedup_by_name`
- [x] `test_value_dedup_by_column_and_value`
- [x] `test_three_way_results_never_overwrite_each_other`

## 三、B 组 · 三路缺一不可 [L0]（5 条，collect 7 条）

- [x] `test_recall_column_failure_is_not_silent`（不抛 + 空 list + stage + warning 四点分别断言）
- [x] `test_recall_metric_failure_is_not_silent`
- [x] `test_recall_value_failure_is_not_silent`
- [x] `test_single_route_failure_leaves_other_two_intact`（parametrize 3 路）
- [x] `test_graph_reaches_end_when_es_unavailable`（图级 `graph.astream` 到末 stage）
- [x] 只断言「降级可见 + 另两路照常 + 整轮跑完」，不断言「缺一路就拒绝」

## 四、C 组 · 三路召回参数 [L1]（3 条）

- [x] `test_search_defaults_match_spec_table`（从 spec.md 表格解析，不硬编码）
- [x] `test_recall_nodes_do_not_override_search_defaults`（AST：不传 kwargs）
- [x] `test_multi_keyword_union_has_no_upper_bound_except_keywords_times_limit`

## 五、反证（逐个注入 + 恢复）

- [x] A1 字段去重改「后到覆盖」→ `test_field_dedup_keeps_first_arrival` 红（保留先到者断言）
- [x] A2 examples 无条件 append → `test_field_examples_union_without_duplicates` 红
- [x] A3 指标去掉 `if not in` → `test_metric_dedup_by_name` 红
- [x] A4 取值改「后到覆盖」→ `test_value_dedup_by_column_and_value` 红（`'dup' == 'dw'`）
- [x] B1 字段节点 `except` 改 `raise` → `test_recall_column_failure_is_not_silent` 红
- [x] B1b 字段节点删 `writer(...)` → stage 断言红
- [x] B1c 字段节点 `except` 体清空 → 红
- [x] B-graph `recall_value.py` `except` 改 `raise` → `test_graph_reaches_end_when_es_unavailable` 红
      （`RuntimeError: 模拟 ES 停机`）
- [x] C1 `ColumnQdrantRepository.search` limit 5 → 10 → `test_search_defaults_match_spec_table` 红
      （`AssertionError: 字段向量：spec limit 5 与 ... 默认值 10 不一致`）
- [x] C2 `recall_column.py` 的 `search(embedding)` 加 `limit=10` → `test_recall_nodes_do_not_override_search_defaults` 红
      （`实际关键字参数：['limit']`）
- [x] 全部恢复；四个业务文件与 `git show HEAD:` 逐字节一致

## 六、映射登记 + 注释改写

- [x] `spec_verifiers.yaml:771-781` 改写为「已由 `retrieval-contract-tests` 改为行为级测试」
- [x] 新增 `retrieval-contract#三路召回参数（当前值） [L1]`（3 个 node_ids，note 含 partial 声明）
- [x] 新增 `retrieval-contract#三路缺一不可 [L0]`（5 个 node_ids，note 含「降级不静默」边界）
- [x] 新增 `retrieval-contract#融合规则 [L1]`（5 个 node_ids，note 含 id 约定与覆盖边界）
- [x] `owner: 召回链路负责人`

## 七、改 `L0_MAP`

- [x] `scripts/check_contracts.py:102` 改为 `单测 test_retrieval_contract(13)（节点级+图级降级） + eval C04`
- [x] N=13 与 AST 实测 `def test_` 数一致（探针③ 校验）

## 八、文档同步

- [x] `roadmap/11` 三态副本 3 处 → 53/24/1/78（整行 + 引用块首行 + 续行）
- [x] `roadmap/11` B 档行：已处理 7 条、剩 1 条（`conversation-storage#前端契约`）
- [x] `roadmap/11` 引用块 B 档句 → 只剩 `conversation-storage#前端契约`
- [x] `TEMP-work-plan.md` T1 清单 / 剩余顺序 / 计数核对表
- [x] `AGENTS.md:76` 单测条数 400 → 415（探针 [6/8] 报的实数）
- [x] 未归档 → 归档数 80 与「最近三条」不动

## 九、验收

- [x] `pytest tests/test_retrieval_contract.py -q`：15 passed
- [x] `pytest -q`：400 → **415 passed**
- [x] `check_evidence --specs`：**53 / 24 / 1 / 78**，BROKEN 0，PASS
- [x] 八条探针 PASS
- [x] `check_contracts.py --self-test` PASS
- [x] `openspec validate retrieval-contract-tests --strict`：valid
