# 任务：图拓扑测试落地

## 一、删除 `test_agent_e2e.py` 与三处连带

- [x] 删除 `data-lx-agent/test_agent_e2e.py`（124 行）
- [x] `README.md:100` 目录树删掉 `└── test_agent_e2e.py   真实环境端到端测试` 该行（末尾 `└──` 需前移给 `frontend/`）
- [x] `openspec/roadmap/06-落地执行清单.md:92-93` 第 4 步：命令改为 `uv run python -m pytest tests/test_graph_traversal.py -q`，并注明「原 `test_agent_mock.py` 已迁入 `tests/`，见 `graph-traversal-test`」
- [x] `data-lx-agent/tests/test_access_plan.py:73` docstring 改措辞（**只改文字，测试体不动**）

## 二、迁移 `test_agent_mock.py` → `tests/test_graph_traversal.py`

### 三层失败逐层补（摸底实测）

- [x] **层 1** `_make_state` 补齐 28 字段，照抄 `app/services/query_service.py:_build_state`（:217-245）
- [x] **层 1** 注入假 `identity`：`hq_admin` / `/HQ/` / 全 visible_cols（`public` + `cost`）
- [x] **层 2** `MockDWMysqlRepository` 加 `fetch_store_ids(org_paths) -> ["S00001"]`
- [x] **层 3** `execute_sql` 按 SQL 分支：
  - 含 `dim_org` → 返回组织表结构，**列名照 `conf/meta_config_chain.yaml` 真实定义**：`org_id` / `org_name` / `org_type` / `parent_id` / `path` / `level`
  - 其他 → 返回既定结果 `[{"ok": 1}]`
- [x] **测试 2 专有坑** 假 SQL 换成含 `fact_order` 的（原 `SELECT * FROM nonexistent_table` 不含任何 `SCOPE_TABLES` 事实表 → `inject_scope` 在 `validate_sql` 之前就 `fatal_error`，`correct_sql` 一次不触发）
- [x] 文件迁到 `tests/test_graph_traversal.py`，函数名加 `test_` 前缀（原本已是 `test_normal_flow` / `test_retry_limit`，不冲突）
- [x] **不加 `pytest-asyncio`**：保留 `asyncio.run(...)` 包成同步函数

### 断言保留并加强

- [x] 测试 1 保留三条：`stages` 非空 / 末 stage == `执行SQL并返回结果` / `results` 非空
- [x] 测试 1 **新增**：stages 序列包含三路召回各一次 —— `获取相关列信息` / `召回指标数据` / `获取字段实际取值` 三个 stage 名都出现
- [x] 测试 2 保留：`SQL修正` 出现次数 == `MAX_SQL_RETRY`（=3）
- [x] 测试 2 **新增**：retry 到 3 次后 `state["error"]` 非空（证明「图把可补帧的 error 留给了服务层」）
- [x] 测试 2 的 docstring 写明：**图本身不推 error 帧**（实测 0 帧），补帧责任在 `QueryService`，已有 `test_silent_termination.py::test_retry_exhausted_emits_error_frame` 覆盖

### 文件头 docstring

- [x] 写明迁移来源（`test_agent_mock.py`）与迁移日期（2026-12-28）
- [x] 写明「为什么在 `tests/` 而不是根目录」：`testpaths = ["tests"]` 使根目录脚本永远收不到，这正是它 12-24 失效至今的原因
- [x] 写明「为什么用 `asyncio.run` 而非 `pytest-asyncio`」：不为一个文件引入新插件

## 三、反证

- [x] 临时删 `graph.py` 的 `add_edge("extract_keywords", "recall_metric")`
- [x] `pytest tests/test_graph_traversal.py -q` **必须红**，且报错应点名 `召回指标数据` 缺失
- [x] 同时记录：其余 263 条单测、八条探针、42 条评测各自的结果（**这组对照就是「只有它能抓」的证据**）
- [x] 改回，复跑全绿

## 四、`roadmap/11:171` 标记

- [x] 「`test_agent_mock.py` 已失效」改为删除线 + ✅ 已修复，写明迁入路径与 `test_agent_e2e.py` 删除理由

## 五、验收

- [x] `pytest tests/ -q` → **265 条**（263 + 2）收集数达标；实测 `260 passed / 3 failed / 2 skipped`，3 条失败全部是 MySQL 未启动（`test_claim_args` 1 条 + `test_grain_yaml` 2 条），与本次改动无关（这 3 个文件不在 diff 里）
- [x] `AGENTS.md:43` 单测条数 263 → 265
- [x] 反证对照表已记录（新测试红 / 其余绿）
- [x] `git status` 里根目录不再有 `test_agent_*.py`

## 验收结果（2026-12-28 实跑）

- [x] **`pytest tests/ -q` → 265 条全部通过**：`265 passed`（DB 起来后复跑，无 failed / 无 skip）
- [x] **八条探针全 PASS**：`[check_contracts] PASS`，探针⑥ 报「14 组数字与真值一致」，`AGENTS.md` 的 265 已被它认可
- [x] **全量评测 40/41（首轮）+ C02 复跑 3/3 全过**。C02 是 flaky，不是本次引入：
  - 首轮失败形态：模型漏写外层的「全品类合计」分母，把 `GROUP BY category_l1` 直接当成结果，于是 `category_share_pct` 算出 **100.00**（膨化 ÷ 膨化），SQL 在 `GROUP BY f.` 处被截断
  - 复跑 3 轮：`[PASS] C02 (3/3)`，实际值 **18.77**，与 gold_sql 一致
  - 判定：**LLM 口径漂移**，与图拓扑/测试迁移无关（本项 `git diff app/` 为空）
- [x] 反证对照表已记录（见下）
- [x] `git status` 里根目录不再有 `test_agent_*.py`

### 反证对照表（本项的核心证据）

**操作**：临时删 `app/agent/graph.py:159` 的 `add_edge("extract_keywords", "recall_metric")`

| 检查项 | 删边前 | 删边后 | 差异 |
|---|---|---|---|
| `tests/test_graph_traversal.py` | 2 passed | **1 failed / 1 passed** | ← **只有它变** |
| 其余单测（263 条） | 263 passed | 263 passed | 无 |
| **全量 pytest** | 265 passed | **264 passed / 1 failed** | 唯一的 failed 就是新测试 |
| 探针 `[1/8]`～`[8/8]` | 8/8 OK | **8/8 OK** | **无**（探针⑥ 照样 PASS） |
| 探针 `[6/8]` 文档数字 | OK（14 组） | OK（14 组） | 无 |

**结论**：删掉一条边之后，**263 条单测、八条探针全部照旧全绿**，只有本文件会红，
且红的位置精确指向缺失的 stage：

```
AssertionError: 三路召回缺一路：stage「召回指标数据」未出现。
  实际 stage 序列：['解析数据辖域', '辖域解析完成（1 家门店）', ..., '提取查询关键词', ...]
```

这就是「只有它能抓」的证据。反证用的 `graph.py` 已逐字恢复，
`git diff data-lx-agent/app/agent/graph.py` 为空。

### 环境说明（首轮为何有 2 条探针红、3 条单测红）

首次运行时 MySQL / Qdrant 未启动，表现为：

- 探针 `[2/8]` FAIL（`Qdrant localhost:6333` 拒连）、`[7/8]` FAIL（7 条 SQL 验证器连不上 MySQL）
- 单测 3 条红：`test_claim_args::test_all_null_to_without_user_succeeds_dry_run`、`test_grain_yaml::test_unique_matches_db`、`test_grain_yaml::test_all_dw_tables_declared`（均 `Can't connect to MySQL server on 'localhost'`）

这三个测试文件**不在本次 diff 里**。库起来后复跑，全部恢复：
`265 passed` + `[check_contracts] PASS`。
