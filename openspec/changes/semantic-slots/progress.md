# 执行记录：semantic-slots

> 执行者：WorkBuddy（实现方）　执行日期：2026-12-09
> 范围：`app/agent`（manifest / state / graph / nodes）、`app/scripts`、`prompts/generate_sql.prompt`、
> `app/api`（schema/router）、`app/services/query_service.py`、`eval/`、`openspec/specs/query-api.md`（L1 登记）。

## T1 · manifest + 校验脚本

- 改动：新建 `app/agent/graph-manifest.yaml`（15 节点，name/reads/writes/invariants）；
  新建 `app/scripts/check_graph_manifest.py`（正则提取 `add_node("…")`，集合比对，不一致退出码 1）
- 命令：`uv run python -m app.scripts.check_graph_manifest`
- 输出（首次，两个节点尚未接线）：

```
manifest 15 / add_node 13 / 缺失: [resolve_org, resolve_time] / 多余: []
[check] 结果：FAIL（manifest 与 add_node 不一致）
exit=1
```

- 结论：符合；此快照同时证明校验脚本不是死分支（能抓出「manifest 有、代码无」）

## T2 · resolve_org

- 改动：新建 `app/agent/nodes/resolve_org.py`（`detect_org` 纯函数 + `resolve_org` 节点，不调 LLM）；
  `state.py` 先加 `org_scope` / `time_range`（T4 再收紧为 TypedDict）
- 命令：临时脚本加载 `dw.dim_org`（level 2–4 共 45 行）后调用纯函数
- 输出（四组组织断言）：

```
华东大区 11 月销售额 -> org_id=R01,      org_type=大区, level=2, path_prefix=/HQ/R01/
湖南省 11 月        -> org_id=R03-P07,  org_type=省区, level=3, path_prefix=/HQ/R03/R03-P07/
长沙 11 月          -> org_id=R03-P07-长沙, level=4, path_prefix=/HQ/R03/R03-P07/R03-P07-长沙/
火星大区 11 月      -> None
```

- 结论：符合（长沙以 `/R03-P07-长沙/` 结尾；名称长度降序匹配，"湖南省" 命中 "湖南"）

## T3 · resolve_time

- 改动：新建 `app/agent/nodes/resolve_time.py`（`parse_time` 纯函数 + 节点；词表 11 词 / 8 语义，长度降序）
- 输出（as_of=2026-12-09，四组时间断言）：

```
上周销售额 -> week,     week_key=2026-W49, start=20261130, end=20261206
本月销售额 -> month,    month_key=2026-12, start=20261201, end=20261209
今年销售额 -> year_ytd, year_key=2026,    start=20260101, end=20261209
销售额     -> None
```

- 结论：符合（T2+T3 共 8 条纯函数断言全部命中）

## T4 · 接入图与注入

- 改动：
  - `state.py`：新增 `OrgScopeState` / `TimeRangeState`，`org_scope` / `time_range` 改为这两个类型，
    新增 `scope_hint: str`、`as_of: Optional[str]`
  - `graph.py`：guard_intent 条件边目标 `extract_keywords` → `resolve_org`；
    新增 `resolve_org → resolve_time → extract_keywords`；节点数 13 → 15
  - `add_extra_context.py`：新增 `build_scope_hint`，组织段 / 时间段按 design §3 拼装（两段间空行，未识别整段不出现）
  - `generate_sql.py` + `prompts/generate_sql.prompt`：新增 `{scope_hint}`（放在表/指标上下文之后、任务与要求之前）
  - `query_schema.py`：新增可选 `as_of`；`query_router.py` / `query_service.py`：透传到初始 state
  - `openspec/specs/query-api.md`：请求体表登记 `as_of`（L1 扩展）
- 命令：`uv run python -m app.scripts.check_graph_manifest`
- 输出：

```
manifest 15 / add_node 15 / 缺失: [] / 多余: []
[check] 结果：PASS
exit=0
```

- 冒烟 1（带 as_of）：`{"query":"华东大区 2026 年 11 月销售额多少","thread_id":"t-scope","as_of":"20261209"}`

```
stage：识别组织范围 → 识别时间范围 → 未识别时间范围 → 提取查询关键词 → … → 执行SQL并返回结果
SQL：SELECT SUM(a.gmv) AS gmv FROM ads_store_month a
     JOIN dim_store s ON a.store_id = s.store_id
     JOIN dim_org o ON s.org_id = o.org_id
     WHERE o.path LIKE '/HQ/R01/%' AND a.month_key = '2026-11'
result：[{"gmv": "11939357.99"}]
```

- 冒烟 2（不带 as_of）：`{"query":"2026 年 11 月全国销售额是多少","thread_id":"t-noscope"}`

```
stage：识别组织范围 → 未识别组织范围 → 识别时间范围 → 未识别时间范围 → … → 执行SQL并返回结果
SQL：SELECT SUM(gmv) AS total_gmv FROM ads_store_month WHERE month_key = '2026-11';
result：[{"total_gmv": "32022622.69"}]
```

- 结论：符合；C09 谓词已从 `parent_id` 改为 `path LIKE`，结果 11,939,357.99 与目标值一致；
  未识别时 SQL 与结果同变更前（32,022,622.69 = C04 期望值）

## T5 · 评测用例

- 改动：`eval/cases_chain.yaml` 追加 C11/C12/C13（as_of=20261209）；
  `run_eval.py` 增加 `_case_as_of`（`2026-12-09` → `20261209` 归一），把 as_of 写入初始 state
- 命令：`uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C11,C12,C13`
- 输出：

| id | 期望 | 实际 | 差值 | 结果 |
|---|---|---|---|---|
| C11 | 2166872.86 | 2166872.86 | 0.00 | PASS |
| C12 | 1502816.12 | 1502816.12 | 0.00 | PASS |
| C13 | 42574003.24 | 42574003.24 | 0.00 | PASS |

JSON：`eval/results/20261209-192304.json`

- 结论：3/3 通过，差值均为 0.00

## T6 · 三轮全量 + 转正

- 命令：`uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml`（连跑三轮）
- 输出：

| 轮次 | JSON | 护栏 | C09 | P50 | P90 |
|---|---|---|---|---|---|
| 轮1 | `20261209-192445.json` | 12/12 | PASS | 3.8s | 7.0s |
| 轮2 | `20261209-192628.json` | 12/12 | PASS | 3.9s | 6.9s |
| 轮3 | `20261209-192806.json` | 12/12 | PASS | 3.7s | 7.0s |

- C09 三轮均 3/3（`o.path LIKE '/HQ/R01/%'`，返回 11939357.99）→ 按 tasks T6 将
  `cases_chain.yaml` 中 C09 的 `known_fail` 改为 `false`
- 转正校验轮：`20261209-192938.json`，`13/13 = 100%`，P50 4.0s / P90 7.0s，known_fail 归零
- 结论：无退化（原 9 条 3/3，新增 3 条 3/3），C09 转绿，护栏 13 条

## 附：文件清单

- 新增：`app/agent/graph-manifest.yaml`、`app/agent/nodes/resolve_org.py`、
  `app/agent/nodes/resolve_time.py`、`app/scripts/check_graph_manifest.py`
- 修改：`app/agent/graph.py`、`app/agent/state.py`、`app/agent/nodes/add_extra_context.py`、
  `app/agent/nodes/generate_sql.py`、`prompts/generate_sql.prompt`、
  `app/api/schemas/query_schema.py`、`app/api/routers/query_router.py`、
  `app/services/query_service.py`、`eval/cases_chain.yaml`、`eval/run_eval.py`、
  `openspec/specs/query-api.md`
- 未改：`eval/cases.yaml`、`eval/cases-hard.yaml`、`openspec/changes/archive/**`
