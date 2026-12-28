# 图拓扑测试落地（graph-traversal-test）

## Why

### 病根：`test_agent_mock.py` 从来没被任何门禁跑过

`data-lx-agent/test_agent_mock.py`（222 行）是**唯一一个**「不连真实依赖、把 18 节点拓扑从头跑到尾」的东西。它守的不是某个节点对不对，而是**图的组装本身**：边连错、节点漏挂、条件路由写反。

但它同时满足三个「跑不到」：

1. `pyproject.toml:37` 是 `testpaths = ["tests"]`，文件在 `data-lx-agent/` 根目录 → **pytest 默认收不到**（显式指定文件名能收到 2 条，但没人这么跑）
2. `scripts/check_contracts.py` 八条探针零命中
3. `AGENTS.md` 的验证命令零提及；CI 也没有

于是 2026-12-24 它失效后**没人发现**：`_make_state` 只给 14 个字段、无 `identity`，`resolve_scope` 直接 `fatal_error` → 零 stage 帧 → `AssertionError: 未输出任何 stage 进度`。而 263 条单测、8 条探针、42 条评测**全部照旧全绿**。

`openspec/roadmap/11-进度总览.md:171` 已记录这条欠账，状态「未修」，理由写着「下次做第 8 项时一并修，或出现『需要脚本级冒烟』的需求时」。

### 病根的下一层：这个覆盖空白至今仍在

2026-12-28 摸底实测（只读，未改文件）确认：**全部 42 个测试文件里，没有任何一条真的跑 `graph.astream`**。

- `tests/test_query_endpoint.py` 的 `_FakeGraph` 冒充 graph
- `tests/test_clarify_push.py:5` 明说「不测 graph.astream 的路径」
- `app/scripts/check_graph_manifest.py` 只比对 `add_node` 名单，**manifest 里没有 edges 字段** → 边是纯人工

也就是说：**删掉 `graph.py` 里任意一条 `add_edge`，263 条单测全绿、8 条探针 PASS、42 条评测也可能过（只要模型凑巧给出 SQL）**。这不是理论风险，本次反证就实测了这一组对照。

### 为什么顺手删 `test_agent_e2e.py`

同一个目录下还有 `test_agent_e2e.py`（124 行）。摸底的结论是它**没有独有价值**：

| 理由 | 证据 |
|---|---|
| **零断言、退出码恒 0** | 失败只 `print` + `logger.error`，CI 永远绿。它不是测试，是带 print 的 demo |
| **被三重覆盖** | `scripts/smoke_query.py`（真 HTTP + SSE + 鉴权）、`eval/run_eval.py`（42 条带 gold_sql 判据）、`QueryService` 路径 |
| **绕过服务层** | 它 `import graph` 后进程内直调 `graph.astream`，**线上根本不走这条路径**。`eval/run_eval.py:499-503` 已写明「改造前是直接 `graph.astream` + 手工读 `aget_state`，那段手工复现正是漂移源」——留着它就是留一个「正确路径的反面示范」 |
| **内容已过期** | 6 个问题里 `复购率` 在 `conf/meta_config_chain.yaml` **零命中**（不是已定义指标）；`2025 年` 不在当前数据窗口（`cases_chain.yaml` 全用 `as_of: 2026-12-09` + `2026 年 11 月`）；注释仍写「自营超市」（`retail-rebrand` 之前措辞） |

修它的成本 > 重写：要补 identity、重校 6 个问题的期望、加断言——**而加了断言它就变成 `run_eval` 的劣化复制品**。

---

## What Changes

### 一、迁移（`test_agent_mock.py` → `tests/test_graph_traversal.py`）

摸底实测出**三层**失败，逐层都要补（不是「补个假身份就行」）：

| 层 | 现象 | 补什么 |
|---|---|---|
| 1 | `resolve_scope:100` 报 `identity 为空，拒绝查询` → `route_on_fatal` → END，**零 stage 帧** | `_make_state` 补 `identity` + 其余 13 个字段 |
| 2 | `AttributeError: 'MockDWMysqlRepository' object has no attribute 'fetch_store_ids'` → `fatal_error: 辖域解析失败` → END | 假仓储加 `fetch_store_ids()` |
| 3 | `KeyError: 'org_name'` —— `execute_sql` 硬编码返回 `[{"ok": 1}]`，而 `resolve_org` 拿它当组织表解析 | `execute_sql` 按 SQL 分支，`dim_org` 返回**真实列名**结构 |

补完三层后实测跑通全程 **18 个 stage** 到 `执行SQL并返回结果`。

**另有一个独立坑（测试 2 专有）**：原脚本的假 SQL 是 `SELECT * FROM nonexistent_table`，不含 `SCOPE_TABLES` 里任何事实表 → `inject_scope` 直接 `fatal_error: 无法定位需注入的门店维度表，拒绝执行` → **在 `validate_sql` 之前就 END，`correct_sql` 一次都不触发**（实测 `SQL修正 次数 = 0`）。换成 `SELECT * FROM fact_order` 后 → `SQL修正 次数 = 3` ✅。这一层是 `inject_scope` 加进来之后才出现的，12-03 写脚本时还没有这个节点。

### 二、断言加强

原脚本的断言保留，各加一条：

- **测试 1** 加「stages 序列包含三路召回各一次」——`获取相关列信息` / `召回指标数据` / `获取字段实际取值` 三个 stage 名都出现。这是「三路并行」**唯一的机器证据**（三个节点用 `graph_builder.add_edge("extract_keywords", ...)` 并发扇出，删掉其中一条边后下游 `merge_retrieved_info` 仍会被另外两路触发，所以**只断言 `merge` 到达是不够的**，必须逐个点名）
- **测试 2** 加「retry 到 3 次后出现 error 帧」。⚠️ **实测发现的真相**：图本身**不推** error 帧（`流里的 error 帧数 = 0`，错误只在 `state["error"]` 里）。补帧是 `QueryService.query` 的收尾逻辑（`_cleanup` 认 `fatal_error` / `clarify` / `error` 三者），已有 `tests/test_silent_termination.py::test_retry_exhausted_emits_error_frame` 覆盖。
  **所以本条断言只能落在「state 里留有可补帧的 error」**，并在测试里写明「补帧责任在服务层，本测试证明图把信息留给了它」。写成「图必须推 error 帧」会直接红——那是把服务层的契约错记到图层。

### 三、反证（这一步决定本项有没有价值）

删 `graph.py` 的 `add_edge("extract_keywords", "recall_metric")`：

- `tests/test_graph_traversal.py` **必须红**（`召回指标数据` 不出现）
- 同时记录**其余 263 条单测、八条探针、42 条评测是否照旧全绿**

这组对照表就是「只有它能抓」的证据。改回后复跑全绿。

### 四、删除（`test_agent_e2e.py`）与三处连带

删除 1 个文件（124 行），连带改 3 处引用：`README.md:100` 目录树、`06-落地执行清单.md:92-93` 验收命令、`tests/test_access_plan.py:73` docstring（**只改措辞，那条测试本身不动**）。

### 五、`roadmap/11:171` 标记

待升级项「`test_agent_mock.py` 已失效」改为删除线 + ✅ 已修复。

---

## Why not 加 `pytest-asyncio`

`tests/` 已有 263 条，一直没引这个插件。为一个文件引入新依赖的代价：`pytest.ini` 加配置、`asyncio_mode` 的选择（`strict` / `auto`）、以及**所有现存 async 测试的行为可能改变**（虽然现在没有 async 测试，但给未来埋了一个隐式约定）。

用 `asyncio.run(...)` 包成同步函数即可，零依赖、零配置、行为与显式运行完全一致（原脚本本来就是这么跑的）。

## Why not 修 `test_agent_e2e.py`

见上「为什么顺手删」。核心一句：**它测的路径线上不走，而线上走的那条已被 `smoke_query.py` + `run_eval.py` 更强地覆盖**。

---

## 边界（本次不做什么）

- **不动 `app/` 任何代码**（本次只删脚本、迁测试、改文档）
- **不动 `graph.py` 的边**——反证时临时删、跑完立刻改回
- **不删 `tests/test_access_plan.py::test_fallback_matches_direct_computation`**：它守的是 `AccessPlan` 回退分支（`state.get("access_plan") or AccessPlan.from_identity(...)`），迁移后的脚本**仍然跳过 `resolve_scope` 的鉴权前置**（虽然补了 `identity`，但 `access_plan` 由 `resolve_scope` 产出 —— 迁移版会真的经过 `resolve_scope`，所以这条测试的语境要改措辞而不能删）
- **不改 `06-落地执行清单.md` 的第 5 步（评测）**：那是另一件事

## 手工验证边界（探测不到的地方）

- **反证只能证明「边被删后测试红」**，不能证明「所有边都被守住」。反证覆盖的是 `extract_keywords → recall_metric` 这一条；另两条召回边与门禁边、注入边、纠错边**没有逐条反证**（成本 = 每条约 2 分钟，8 条边全做约 20 分钟）。本项只做一条，作为「手法有效」的抽样证明。
- **`check_graph_manifest.py` 仍不校验边**。本项没有把边纳入 manifest——那是另一个变更（`S4` 的邻居，TEMP-work-plan 里 `S4` 等第 3 次触发）。本项只是**让边有一个运行期守卫**，不替代声明期校验。

## 已知环境前提

> **本项验收的环境前提**：`graph-traversal-test` 首次跑时 MySQL / Qdrant 未启动，
> 出现过 3 条 DB 测试红（`test_claim_args` 1 条 + `test_grain_yaml` 2 条）
> 与探针 2/7 红。服务起来后全部恢复（265 passed + 8/8）。
> 换机器或无服务环境时，这三条会红——**那是环境，不是回归**。
> 不另设 KNOWN-ISSUES.md：这信息只属于本次变更。

具体表现（2026-12-28 实录）：

| 项 | 无服务时 | 有服务时 |
|---|---|---|
| `pytest tests/` | `260 passed / 3 failed / 2 skipped` | **`265 passed`** |
| 3 条失败 | `test_claim_args::test_all_null_to_without_user_succeeds_dry_run`、`test_grain_yaml::test_unique_matches_db`、`test_grain_yaml::test_all_dw_tables_declared`（均 `Can't connect to MySQL server on 'localhost'`） | 全绿 |
| 探针 `[2/8]` 向量点数 | FAIL（Qdrant `localhost:6333` 拒连） | OK（72/72, 17/17） |
| 探针 `[7/8]` 证据校验 | FAIL（7 条 `metric-governance` 验证器连不上 MySQL） | OK |
| 探针 `[6/8]` 文档数字 | **OK**（与 DB 无关） | OK |

**这三个失败测试文件不在本项 diff 里**，本项也没有改动它们。
判据很简单：`git diff --name-only` 里没有 `test_claim_args.py` / `test_grain_yaml.py`。

⚠️ `dw_mysql_client_manager.init()` **不报错**——它只构造 engine，不建连接。
判断「库到底通没通」必须真发一条 `SELECT 1`，不能看 `init()` 是否抛异常。
本项第一次误判就栽在这里。
