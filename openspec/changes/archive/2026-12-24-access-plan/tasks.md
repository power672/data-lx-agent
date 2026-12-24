# Tasks

> **补记说明**：本变更的代码与测试先于档案落地（2026-12-24）。
> 下表中每条 `[x]` 后面附的是**已经发生的事实**（实测数字、命令输出、失败记录），
> 不是计划。凡是事后才发现判断错了的地方，都在对应条目里直说。

## 1. 结构与产出

- [x] 1.1 `access_plan.py`（`frozen` + `from_identity` + 失效条件 docstring）
  - `app/agent/access_plan.py`，85 行（含 docstring）
  - `@dataclass(frozen=True)`，**只有** `allowed: frozenset[str]` 一个字段
  - `frozen=True` 的理由写进类 docstring：判决一旦产出不该被下游改写；
    若某节点需要改它，说明该信息本属另一结构
  - 模块 docstring 写清「为什么要它 / 快照前提（附 grep 证据）/ 本版只放 allowed /
    与静默剔除·引用即拒的关系」
  - **失效条件**逐字写入：若将来实现会话中途换身份（hq 代看 / 身份提升 /
    token 续期重签），前提会破，必须改成每次重建
  - `from_identity` 用 `identity.get("visible_cols") or ()`，不用下标，
    理由写进方法 docstring（见 3.2 反证）
  - 冒烟实测：
    ```
    None      -> frozenset()
    dict      -> frozenset({'cost', 'public'})
    None值    -> frozenset()
    frozen?   -> FrozenInstanceError（不可变生效）
    ```

- [x] 1.2 `state` / `_build_state` 加字段与默认值
  - `app/agent/state.py`：`access_plan: NotRequired[Optional[AccessPlan]]`
    + 补 `from typing import NotRequired` + `from app.agent.access_plan import AccessPlan`
  - 为什么 `NotRequired`：只有 `_build_state` 显式给值，
    测试/脚本里的最小 state（14 个字段）不必补
  - 为什么默认 `None` 而不是空 AccessPlan：`None` 让「未经 resolve_scope」
    与「判定为无权限」可区分，后者是明确拒绝，不是静默放行（P1 铁律）
  - `query_service._build_state` 加 `access_plan=None`，与其余字段显式给默认值一致

- [x] 1.3 `resolve_scope` 产出（成功分支）；失败分支不产出
  - `app/agent/nodes/resolve_scope.py` 成功 return 加
    `"access_plan": AccessPlan.from_identity(identity)`
  - 三条失败分支均**不产出**（原样 return，未加本字段）：
    `identity is None` → `fatal_error="未经鉴权，不得查询"`；
    `not store_ids` → `fatal_error="辖域解析为空"`；
    查库异常 → `fatal_error=f"辖域解析失败：{e}"`
  - 为什么在这里产出：图上 `resolve_scope` 是**最早同时具备行与列输入**的节点。
    之前只有 `guard_intent`，它读 `query` 判意图、不碰 identity。
    （行：`store_ids`；列：`identity.visible_cols`）

## 2. 替换与文档

- [x] 2.1 5 处替换（签名未变；`execute_sql` 两段共用同一 `allowed` 变量）
  - 4 处构造替换为：
    `allowed = (state.get("access_plan") or AccessPlan.from_identity(state.get("identity"))).allowed`
  - **签名一个都没变**，4 个节点都还是 `(state, Runtime[DataAgentContext])`
  - `execute_sql` 的第 2 段**没有独立构造**，与 1c 共用第 56 行的 `allowed`：
    `58` 行引用即拒、`72` 行静默裁剪，两段同一变量
  - 删掉了原先紧邻的 `identity = state.get("identity")` 一行（已不再使用），
    4 个文件均确认 `grep "identity = state.get"` 残留 = 0
  - 保留的差异（未抹平）：①②③⑤ 静默剔除、④ 抛异常引用即拒

- [x] 2.2 `graph-manifest` 补 6 处 `reads`/`writes`（**人工核对，无探针可证**）
  - `resolve_scope.writes` 加 `access_plan`；invariants 加一条说明
    成功分支产出、失败分支不产出
  - 顺手修一条**已过期**的 invariant：原写 `缓存 key = (role, sorted(org_paths))`，
    2026-12-24 上一变更已把 `role` 从 key 里去掉，改为 `(sorted(org_paths))，TTL 60s`
  - `recall_column` / `recall_value` / `execute_sql` 的 `reads`：
    `[keywords]` / `[sql]` → 加 `identity, access_plan`
  - `merge_retrieved_info.reads` 补 `identity, access_plan`
  - `filter_metric.reads` 补 `identity`（它读 `role`，原先也没声明）
  - 校验：`check_graph_manifest.py` → `manifest 18 / add_node 18 / 缺失: [] / 多余: []`
    / **PASS**（但只比对节点名集合）
  - ⚠️ **无探针能证明 reads/writes 补对了**：`check_graph_manifest` 只比对节点名
    （`roadmap/11:142` 已记「已发生 2 次」）。本次 6 处靠人工对着代码 `grep` 逐条核对。

## 3. 测试与反证

- [x] 3.1 `test_access_plan.py` 4 条
  - `tests/test_access_plan.py`，105 行
  - ① `from_identity(None).allowed == frozenset()`，并断言类型是 `frozenset`
  - ② `{"visible_cols": ["public","cost"]}` → `{"public","cost"}`，并钉元素数 = 2
    （防「悄悄加 public」这类兜底）
  - ③ `{"visible_cols": None}` → `frozenset()`，**不得抛异常**
  - ④ `access_plan` 为 `None` 时回退结果与直接算**完全相等**（三路对比：
    有 plan / 无 plan / 直接用原算法），模拟「跳过 resolve_scope」的脚本路径
  - ⚠️ 不新建「5 处节点都读 access_plan」的结构断言——那是测实现，
    改节点要跟着改测试。行为由 C18 + 性质三覆盖
  - 输出：`4 passed in 1.69s`

- [x] 3.2 反证③：`from_identity` 改直接下标 → `TypeError`，测试③ FAIL
  - 改 `frozenset(identity["visible_cols"])`
  - 结果：`1 failed, 3 passed`
  - 错误逐字：`TypeError: 'NoneType' object is not iterable`（`access_plan.py:85`）
  - 这条证明了「`visible_cols` 在类型上必填、运行时可能为 None」是真风险，
    不是假想。已恢复

- [x] 3.3 反证④：节点写成直接下标 → `KeyError: 'access_plan'`，测试④ FAIL
  - 把测试里的回退表达式改成 `state_without["access_plan"].allowed`
  - 结果：`1 failed`
  - 错误逐字：`KeyError: 'access_plan'`（`test_access_plan.py:92`）
  - 这条证明了**回退分支不是防御性冗余**：写成直接下标，
    跳过 `resolve_scope` 的 `test_agent_mock` / `test_agent_e2e` 会立刻 KeyError
  - 已恢复（恢复后 `4 passed in 1.99s`）

## 4. 验收

- [x] 4.1 pytest **248 passed**
  - 244（上一变更后）+ 4（本变更）= 248
  - 首跑后探针⑥ 立刻抓到 `AGENTS.md 单测条数 期望 248 实际 244`，
    改 `AGENTS.md:43` 与 `roadmap/05:6` 的 244→248 后 PASS

- [x] 4.2 `--only C18` PASS（拒绝文案不变）
  - `[PASS] C18 长沙各门店 2026 年 11 月的成本是多少 (r0, 45.75s)`
  - 日志：`WARNING execute_sql:60 - 拒绝引用不可见列：allowed=['public'] denied=['cost']`
  - `allowed=['public']` 这次是**经 AccessPlan 算出来的**（不是现算 `visible_cols`），
    取值与改造前一致——另做了直接验证：
    ```
    area_cs 的 AccessPlan.allowed = {'public'}
    节点读到的 allowed          = {'public'}
    与改造前算法一致            = True
    hq_admin 的 allowed         = {'public', 'cost'}
    ```

- [x] 4.3 性质测试三条 PASS（41/41 · 93/93 · 敏感列含对照）
  - `[check_properties] PASS`
  - 性质一 注入恒等 **41/41**
  - 性质二 辖域封闭 **93/93**（三身份合计，29/29 生效 + 12 跳过）
  - 性质三 敏感列 **PASS**：area_cs 执行前拒绝 `cost`，
    对照 hq_admin 正常执行 `Decimal('1331935.14')`——证明断言真在查权限

- [x] 4.4 全量评测 41/41（**首跑 13/41 是 26 条 `Connection error`，
  测 API 连通性 OK 后完整重跑得 41/41**——单次结果不算数）
  - **首跑**（16:47，`results/20261224-164727.json`）：**13/41 = 31.7%**，28 条 FAIL
    - 失败归类：`Connection error.` × 25、`非列级拒绝的执行错误: Connection error.` × 1、
      `实际结果取不出任何标量` × 1（C09 的 `SUM(...)` 返回 `None`）、
      `查询超时（超过 180 秒）` × 1（C12）、`未收到 clarify 帧` × 1（C17）
    - 26/28 直接指向 **LLM API 网络**
  - **没有直接归因于网络**，先验证：单独测 `get_llm().invoke()` → `API OK: 正常 1.1s`
  - **完整重跑**（17:17，`results/20261224-171756.json`）：**41/41 = 100%**，`[GATE] PASS`
    - chain 36/36、scope 5/5
    - known_fail C13 也 PASS（`42574003.24`，容差 0.01），不计入分子分母
    - 耗时 P50 18.6s / P90 35.1s
  - ⚠️ 教训写在这里：**评测这类外部依赖多的检查，单次结果不算数**。
    与前几轮「红一条就单跑 3 次」同理——只是这次红 28 条，重跑全量比单跑 3 次更快

- [x] 4.5 `test_agent_mock.py` 失败属**既有缺陷**，非本次回归
  - 失败形态：`AssertionError: 未输出任何 stage 进度`，
    日志 `resolve_scope:100 - resolve_scope：identity 为空，拒绝查询`
  - 根因：`test_agent_mock._make_state`（:123）只给 14 个字段，**没有 `identity`**；
    `resolve_scope` 在 `identity is None` 时 `fatal_error` → `route_on_fatal` → END
  - **三条证据**：
    1. `git show HEAD:data-lx-agent/test_agent_mock.py | grep identity` → **零命中**；
       `git show HEAD:...resolve_scope.py:98` 的 `if identity is None` 早已存在
    2. `git diff resolve_scope.py` 里唯一命中 `identity is None` 的是**新增注释**，
       那行 `if` 代码未动
    3. **决定性**：把本次 8 个文件的改动全部 `git stash` 回 HEAD，复跑
       `test_agent_mock.py` → **失败完全相同**（`stage 进度序列` 为空、同一句 AssertionError）。
       已 `git stash pop` 恢复
  - **为什么不修**：不在任务范围内；修它要给这个脚本补假身份 + 假仓储，
    会改变脚本语义。建议单独排期
  - 为什么一直没被发现：它不在 `tests/` 下，pytest 收集不到、探针不跑、CI 不跑
  - 顺带说明：它的失败恰好印证本变更的一个设计参数——`access_plan=None` 时
    回退到 `identity`，但因 `identity` 也是 `None`，回退得空集合（只看 public）。
    **它跑不通的真正原因不是 `access_plan`，是 `identity` 缺失**

## 5. 文档

- [x] 5.1 `roadmap/11` 修 `scope_notice` 的措辞（**它不是违约，`clarify` 才是**）
  - 原文：`scope_notice` 是第五种帧类型，前端 `SSEChunk` 只认 4 种，同样看不到
  - 改为：`scope_notice` **已登记**（`sse-protocol/spec.md:61`），
    基线「前端降级」列明确写「忽略该帧，不显示提示，不中断渲染」——
    **前端现在的行为正是基线允许的**，不算违约。产品上希望它显示属**需求变更**，
    要走 spec 变更（改降级列 + 补前端测试）
  - 并明确：**`clarify` 才是真违约**——`spec.md:62` 要求
    「忽略该帧，**退化为纯文本展示 error 或提示**」，前端只有 `useSSE.ts:36`
    的 `return state`，**连退化都没有**
  - 这个区分很关键：前者是产品需求变更，后者是实现缺陷。处置完全不同
    （前者改 spec，后者修 bug）

## 明确未做

- 未合并 `filter_metric` 的指标判决（输入成熟时间不同，且它读 `role` 查 DB）
- 未引入 `denied_columns`（可变会破坏 `frozen=True`，且建 Plan 时填不出来）
- 未改任何一处签名
- 未修 `test_agent_mock.py`（既有缺陷，见 4.5）
- 未给 `graph-manifest` 的 `reads`/`writes` 加探针（属另一个变更：
  `roadmap/11:142` 那条待升级项的修法）
