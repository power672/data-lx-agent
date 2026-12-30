# `retrieval-contract` 三条 UNMAPPED → MAPPED：行为级测试

## Why

`retrieval-contract` 基线 5 条里，有 3 条自 2026-12-24 三态化以来一直是 UNMAPPED：

- `三路召回参数（当前值） [L1]`（`openspec/specs/retrieval-contract/spec.md:12-27`）
- `三路缺一不可 [L0]`（`:29-45`）
- `融合规则 [L1]`（`:47-58`）

`openspec/spec_verifiers.yaml:771-781` 的块注释写明是**刻意不补**，三条旧反对意见逐字：

> · 三路召回参数：一个 file_contains 只能锁三个值里的一个（0.6/5、0.6/20、
>   0.6/5），且基线要求的是「参数漂移时可追溯」——那是流程，
>   查一个字面既不覆盖参数是否真被用上，也不覆盖漂移。
> · 三路缺一不可：`召回失败，已跳过` 是纯字面，证明的是「写了这句日志」，
>   需求要的是「一路挂掉时另两路照常返回」，没有任何测试做过这种注入。
> · 融合规则：三路结果互不覆盖需要一个能同时喂三路的集成测试，现在没有。

三条反对意见**都是对的**——当时的五种 check 类型（`file_contains` / `sql` /
`file_exists` / `pytest_collects` / `no_machine_check`）确实只能做到字面或
查表。真正的回答不是换种 check 类型，而是**写行为级测试**，再用
`pytest_collects + node_ids` 逐条点名把它们登记为 MAPPED。

另：`scripts/check_contracts.py:102` 的 `L0_MAP` 现在写的是
`"retrieval-contract#三路缺一不可": "eval C04 + 停 ES 人工验证（L2）"` ——
C04 是正常问句、不覆盖单路失败，这是**空心证据**，补测后要改成指向测试的声明。

## What Changes

### 一、新增 `data-lx-agent/tests/test_retrieval_contract.py`

13 个 `def test_`（collect **15** 条，含 1 个 3 路 parametrize），分三组，
**全部纯假件、不连 Qdrant / ES / 真实 embedding**，逐条附反证。

#### A. 融合规则 [L1]（5 条）

| 测试 | 断言 |
|---|---|
| `test_field_dedup_keeps_first_arrival` | 字段按 column id 去重、保留先到者（同 keyword 内 + 跨 keyword 两路） |
| `test_field_examples_union_without_duplicates` | 同字段 examples 取并集、不重复追加（列有「华东」，取值再来华东/华南/华南 → `['华东','华南']`） |
| `test_metric_dedup_by_name` | 指标按 metric name 去重（`id == name` 建库约定，保留先到者，跨 keyword 亦去重） |
| `test_value_dedup_by_column_and_value` | 取值按 (column_id, value) 去重：同 id 两次 → 1 条且保留先到者；同列不同 value → 2 条 |
| `test_three_way_results_never_overwrite_each_other` | 三路落 `retrieved_columns / retrieved_metrics / retrieved_values` 三个独立字段互不覆盖；`merge_retrieved_info` 不回写 `retrieved_*` |

反证：改成后到覆盖 / 去掉 `if not in` / examples 无条件 append → 各自红。

#### B. 三路缺一不可 [L0]（5 条，含 1 个 parametrize 3 路 → collect 7 条）

| 测试 | 断言 |
|---|---|
| `test_recall_column_failure_is_not_silent` | 字段路 `search` 抛 `RuntimeError` → 不抛、返回 `{"retrieved_columns": []}`、writer 收到 stage「字段召回失败，已跳过」、**且 loguru 真的记了 WARNING**（日志与 stage **分开断言**） |
| `test_recall_metric_failure_is_not_silent` | 指标路同构 |
| `test_recall_value_failure_is_not_silent` | 取值路同构 |
| `test_single_route_failure_leaves_other_two_intact`（parametrize 3 路） | 一路炸、另两路照常返回非空，warning 记录恰 1 条 |
| `test_graph_reaches_end_when_es_unavailable` | 图级：`value_es_repository` 换抛异常版跑 `graph.astream` → stage 序列仍含另两路 stage + 失败那条 + 末 stage「执行SQL并返回结果」（整轮不失败） |

⚠️ **只断言「降级可见 + 另两路照常 + 整轮跑完」**，不断言「缺一路就拒绝」——
spec 第一句「缺任意一路都不构成完整召回」只是措辞，没有可判定的 outcome；
实现是 graceful degradation（见 spec「异常隔离约定（2026-12-10 落地）」）。
这条边界写进 `note`，不藏起来。

反证：删 `try/except` → 节点级/图级红；删 `writer(...)` → stage 断言红。

#### C. 三路召回参数 [L1]（3 条）

| 测试 | 断言 |
|---|---|
| `test_search_defaults_match_spec_table` | 从 spec.md 表格**解析**（不硬编码）三行 → 比 `inspect.signature(repo.search)` 默认值：字段 0.6/5、指标 0.6/20、取值 0.6/5 |
| `test_recall_nodes_do_not_override_search_defaults` | AST：三个 recall 节点各恰 1 处 `.search(...)` 调用、只传 1 个位置参数、**无关键字参数**（即吃默认） |
| `test_multi_keyword_union_has_no_upper_bound_except_keywords_times_limit` | 2 个关键词各返回 limit 条互不重复列 → 并集 == 2 × limit 且无重复 |

反证：改一个默认值（limit 5 → 10）→ ① 红；给某调用加 `limit=10` → ② 红。

**partial 声明**：「三路召回参数」的机械判据只覆盖「当前值一致 + 默认值被用上 +
并集上限」；「改动须走变更规则 / 附三轮评测结果」（Scenario「参数漂移可追溯」
后半句）是 **Inspection**，不在判据内——写进 `note`。

### 二、映射登记 + 旧注释改写

`openspec/spec_verifiers.yaml`：

- 改写 `:771-781` 的「刻意不补」块注释为「已由 `retrieval-contract-tests` 改为
  行为级测试（13 个测试函数 / collect 15 条，A/B/C 三组，逐条附反证）」
- 新增三条（键逐字带后缀）：
  - `retrieval-contract#三路召回参数（当前值） [L1]` → `pytest_collects` + 3 个 `node_ids` + `note`（含 partial 声明）
  - `retrieval-contract#三路缺一不可 [L0]` → `pytest_collects` + 5 个 `node_ids` + `note`（含「本条测的是降级不静默」声明）
  - `retrieval-contract#融合规则 [L1]` → `pytest_collects` + 5 个 `node_ids` + `note`（含 id 约定与覆盖边界）
- `owner: 召回链路负责人`（与同基线既有条目一致）

### 三、改 `L0_MAP`

`data-lx-agent/scripts/check_contracts.py:102`：

```diff
- "retrieval-contract#三路缺一不可": "eval C04 + 停 ES 人工验证（L2）",
+ "retrieval-contract#三路缺一不可": "单测 test_retrieval_contract(13)（节点级+图级降级） + eval C04",
```

`N = 13` 是该文件 `def test_` 函数数（探针③ 校验此数）。

## What Does Not Change

- 不改 `retrieval-contract` 基线（无 delta，`skip_specs: true`）
- 不改任何业务代码（`git diff` 业务目录为空；反证注入已逐一恢复）
- 不动 `conversation-storage#前端契约`（仍 UNMAPPED，它要前端测试框架）
- 不归档、不动归档数 80 与「最近三条」

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `pytest tests/test_retrieval_contract.py -q` | 15 passed |
| 2 | 反证逐个注入（A × 5 / B × 3 / C × 2） | 各自 1 failed 且是**断言失败**（非语法错） |
| 3 | `check_evidence --specs` | **53 / 24 / 1 / 78**，BROKEN 0，PASS（剩 `conversation-storage#前端契约`） |
| 4 | `pytest -q` 全量 | 400 → **415 passed** |
| 5 | 八条探针 + `--self-test` | 全 PASS |
| 6 | `openspec validate retrieval-contract-tests --strict` | valid |
