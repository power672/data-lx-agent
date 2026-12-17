# Verification: spec-traceability

> **结论先行**：`spec_verifiers.yaml` 从 0 条映射补到 25 条，
> `check_evidence.py --specs` 得 **MAPPED 25 / BROKEN 0 / UNMAPPED 43**，
> 并用 8 项负向验证证明这 25 条不是假绿。
> `openspec validate --specs` 9 passed、`spec-traceability` valid，
> 单测 164 passed、探针七条 PASS。
>
> **但请读完第四节再引用这个绿灯。** 25 条里只有 6 条摸到测试文件，
> 15 条只有字面证据，4 条无判据。这套映射解决的是「需求被遗忘」，
> 不解决「需求被满足」。
>
> 验证时间：2026-12-17　验证人：本变更执行者　基线快照：68 条 Requirement / 9 份

## 一、25 条映射清单

`query-api`（8 条）

| Requirement | 证据类型 | 指向 |
|---|---|---|
| 接口定义 | `file_contains` | `query_router.py` → `media_type="text/event-stream"` |
| 鉴权契约 [L0] | `pytest_collects` | `tests/test_auth.py`（7 条） |
| 请求体契约（QuerySchema） | `file_contains` | `query_schema.py` → `class QuerySchema(BaseModel):` |
| 多轮对话契约（thread_id） | `file_contains` | `query_service.py` → `_MAX_HISTORY = 5` |
| 跨域（仅本地调试） [L2] | `file_contains` | `main.py` → `allow_origins=["*"]` |
| 生命周期契约 | `file_contains` | `lifespan.py` → `async def lifespan(app: FastAPI):` |
| 中间件契约 | `file_contains` | `main.py` → `request_id_ctx_var.set(uuid.uuid4())` |
| 验收标准（基线） | `manual` | 汇总项，逐条见上 7 行 |

`sse-protocol`（6 条）

| Requirement | 证据类型 | 指向 |
|---|---|---|
| 传输协议 | `file_contains` | `query_service.py` → `data: {json.dumps(obj, ensure_ascii=False, default=str)}` |
| 核心字段（4 个，平级互斥…） [L0] | `file_contains` | `useSSE.ts` → `四字段互斥` |
| 扩展字段登记表 [L1] | `file_contains` | `execute_sql.py` → `"scope_notice":` |
| 文案 [L2] | `file_contains` | `useSSE.ts` → `text: data.stage` |
| 前端解析契约 | `file_contains` | `useSSE.ts` → `buffer.split('\n\n')` |
| 验收标准（基线） | `manual` | 汇总项 |

`org-scope-auth`（11 条）

| Requirement | 证据类型 | 指向 |
|---|---|---|
| 角色与辖域 | `file_contains` | `eval/principals.yaml` → `org_paths:` |
| 行级：辖域谓词 [L0] | `pytest_collects` | `tests/test_inject_scope.py`（6 条） |
| 列级：投影裁剪 [L1] | `pytest_collects` | `tests/test_scope_columns.py`（21 条） |
| 指标级：不可见即不召回 [L1] | `pytest_collects` | `tests/test_metric_visibility.py`（5 条） |
| 越权用例（进评测 L6…） | `file_contains` | `cases_chain.yaml` → `category: scope` |
| 验收标准 | `manual` | 汇总项 |
| 与其它基线的关系 | `manual` | 纯文档依赖表 |
| 身份与辖域解析 | `file_contains` | `resolve_scope.py` → `scope_resolve_failed` |
| 越界问询显式拒绝 | `file_contains` | `resolve_org.py` → `SCOPE_DENY_MESSAGE` |
| 行级注入规则 | `pytest_collects` | `tests/test_inject_scope.py`（与上行共用） |
| 致命错误不可被覆盖 | `pytest_collects` | `tests/test_fatal_error_routing.py`（6 条） |

## 二、强度分布（实测数字，不是估的）

| 验证器类型 | 条数 | 占比 | 强度 | 说明 |
|---|---:|---:|---|---|
| `pytest_collects` | 6 | 24% | **中** | 有测试文件且收集到 >0 条。**只收集不执行**——不说明测试现在是绿的 |
| `file_contains` | 15 | 60% | **弱** | 只证明代码里出现过这个字面。不证明行为、不证明分支可达 |
| `manual` | 4 | 16% | **无** | 不自动校验。有归属、无判据 |
| `sql` | 0 | 0% | — | 未使用：这三份基线的约束都是代码结构而非库内数据 |
| `file_exists` | 0 | 0% | — | 未使用：单靠"文件在"比 `file_contains` 还弱，没有一条需求值得这么记 |

按基线拆：

| 基线 | `pytest_collects` | `file_contains` | `manual` | 合计 |
|---|---:|---:|---:|---:|
| `query-api` | 1 | 6 | 1 | 8 |
| `sse-protocol` | 0 | 5 | 1 | 6 |
| `org-scope-auth` | 5 | 4 | 2 | 11 |
| **合计** | **6** | **15** | **4** | **25** |

`sse-protocol` 一条 `pytest_collects` 都没有——因为**前端零测试**。
这不是选漏了，是没得选（见第六节缺口 5）。

## 三、负向验证：证明 25 条 MAPPED 不是假绿

"0 BROKEN" 有两种可能：① 证据都成立；② 脚本根本不会判失败。
第二种是纯粹的假阳性，而且看起来和第一种一模一样。所以必须反证。

构造 8 个 check，直接调 `check_evidence.eval_check`：

| 用例 | 期望 | 实际 | 结果 |
|---|---|---|---|
| 不存在的文件 | False | False（文件不存在） | ✓ |
| 存在的文件 | True | True（文件存在） | ✓ |
| 文件里没有的串 | False | False（不含） | ✓ |
| 文件里有的串 | True | True（含） | ✓ |
| 正常测试文件 collect | True | True（收集到 7 个测试） | ✓ |
| 空目录 collect | False | False（no tests collected） | ✓ |
| `manual` | True | True | ✓ |
| 未知 check 类型 | False | False（未知 check 类型） | ✓ |

8/8 与预期一致 → **脚本确实会判 FAIL，25 条 MAPPED 是真验过的。**

顺带确认了一件事：空目录 `pytest_collects` 返回的是「收集失败: no tests collected」，
不是「收集到 0 个测试」——`proc.returncode != 0` 这条分支先命中了。
两条分支都在，只是这条路径走的是前者。

## 四、这套映射证明什么、不证明什么

> **这套映射证明的是「证据存在」（traceability），不是「需求被满足」（verification）。**
> 前者防止「需求被遗忘」，后者要靠测试。
> `pytest_collects` 只收集不执行——所以一条需求映射到测试文件，
> 只说明「有人为它写过测试」，不说明「测试现在是通过的」。

具体到本变更的三个反例，都是真实存在的：

**① 一条 `file_contains` 通过了，需求可能仍然没实现。**
`query-api#跨域（仅本地调试） [L2]` 映射到 `allow_origins=["*"]`，绿灯。
但基线要求的是「**本地**放开通配、**生产**必须白名单」——代码里没有
`APP_ENV` 分支，生产会照带通配。绿灯只覆盖了前半句。

**② 一条 `pytest_collects` 通过了，测试可能是红的。**
本次实测 `164 passed`，所以现在是真的绿。但这条映射本身不提供这个保证——
下次有人把 `test_auth.py` 里 7 条全改成 `pytest.skip`，映射仍然绿。

**③ `manual` 连"有什么"都不说。**
4 条 `manual` 里有 2 条是汇总型验收标准（`query-api` / `sse-protocol`），
它们实际上等于「上面几条都成立」，本身没有独立判据；
另 2 条是纯文档性 requirement（`与其它基线的关系`、`org-scope-auth#验收标准`）。
把它们标 `manual` 而不是硬凑一个字面，是为了不制造伪证据。

## 五、两对"共用证据"

用户原任务提示「16 与 24 重复、19 与 23 重复，需注明共用」。
核对后**只有一对成立**，另一对方向相反：

| 判定 | 条目 | 说明 |
|---|---|---|
| **成立** | `行级：辖域谓词 [L0]` / `行级注入规则` | 都映射 `test_inject_scope.py`（6 条）。一条测试确实同时验证「谓词存在」与「注入到最内层 SELECT」。已在两处 `note` 互相注明 |
| **不成立** | `鉴权契约 [L0]` / `身份与辖域解析` | 前者 `test_auth.py` 测 token 解码（签名/过期/缺 claim）；后者 `resolve_scope.py` 测解码**之后**辖域解析失败的分支。两者是链路上下游，不是同一件事，故拆开映射而非共用 |

这一处偏差记在这里，不悄悄按原任务写——按原任务写会让人误以为
「鉴权契约只有一条测试撑着」，实际上 `test_auth.py` 与 `resolve_scope.py`
各自独立。

另外说明为什么 `身份与辖域解析` 选 `resolve_scope.py` 而非 `test_auth.py`：
`test_auth.py` 已经把「token 非法被拒」覆盖了，而基线这条 requirement 的重心是
「**org_paths 解析**为门店集合，解析失败即拒绝」——`test_auth.py` 不碰这一段。

## 六、补映射过程中发现的 5 处真实缺口

这 5 处**不在本变更修**（本变更只补映射），但必须记下来——它们是
"基线写了、实现没有"，属于契约违约，不是映射问题。

| # | 缺口 | 证据 | 严重度 |
|---|---|---|---|
| 1 | `QuerySchema` **没有 `scope` 字段** | 基线字段表列 4 个（query/thread_id/scope/as_of），实现 3 个。全仓 grep `子集\|subset\|issubset` 在代码里 0 命中（命中的 25 个文件全是文档与评测 `--only` 的无关用法） | **中**。**不是漏洞**——不收 `scope` 就没有越界风险（越界由行级注入无条件拦）。缺的是「可选收窄」这个功能。但基线把它写成硬约束，读者会误以为有 |
| 2 | `allow_origins=["*"]` **无生产分支** | `main.py:21` 硬编码通配，无 `APP_ENV` 判断 | 中。L2 级，但生产部署会照带通配 |
| 3 | 越权用例 **10 条 vs 评测 5 条** | 基线列 10 行用例表；`cases_chain.yaml` 里 `category: scope` 只有 5 条（C14–C18） | 中。验收项「10 条 100% 拦截」无从达成 |
| 4 | `request_id` **零测试** | `tests/` 下 grep `request_id` 0 命中 | 低。有实现无回归 |
| 5 | **前端零测试** | `find` 无任何 `*.test.*` / `*.spec.*` | 中。`useSSE.ts` 是 SSE 契约的真正执行点（四字段分派、`\n\n` 切块、未知字段兜底），5 条 `sse-protocol` 映射里有 3 条指向它，全部只能 `file_contains` |

**处置建议（待 Owner 决定）**——按「改动成本 ÷ 收益」排序，`roadmap/11` 同步记了这份顺序：

1. **#3**（改基线文案去条数，10 分钟）——同 `baseline-sync` 的教训：契约不写条数就不会过期。
2. **#2**（加 `APP_ENV` 分支）——纯代码，改动小、语义清楚。
3. **#4**（补一条 `request_id` 测试）——纯测试，不动实现。
4. **#5**（前端测试，成本最高）——要搭前端测试环境（当前零基建），一次投入换长期守护。
5. **#1**（**功能决策**）——「实现 `scope` 收窄」还是「从基线删掉」，**必须 Owner 定**。
   排最后不是因为不重要，是因为它是唯一一个「不知道该做还是该删」的：
   若当初就是有意不做这个功能，那正解是改基线而不是写代码。

注意缺口 1 若走「改基线」路线，开 delta 时**不能改场景名**
（见 `baseline-sync` 的教训，`roadmap/11` 待升级项表）。
缺口 2、3 可合并在一个变更里（都属于「基线与实现对齐」）；4、5 是补测试，可独立开。

本变更**不擅自修**：改基线是 delta 变更，须走 `openspec/changes/` 正轨；
改代码更超出「补映射」的范围。

## 七、剩余 43 条的延后触发条件

不是"以后再说"，是写明何时必须补：

| 基线 | 条数 | 何时补 |
|---|---:|---|
| `metric-governance` | 14 | **下次改这份基线时**必须同时补 |
| `retrieval-contract` | 5 | 同上 |
| `semantic-slots` | 3 | 同上 |
| `sql-security` | 9 | 等拦截逻辑收敛。当前分散在 `validate_sql` / `sql_guard` / `inject_scope` 三处，一条 requirement 对不上一个文件 |
| `conversation-storage` | 8 | 等测试拆分。`test_owner_scope.py` 把归属/读取/写入/API 四类契约混在一起 |
| `eval-contract` | 4 | 低优先。映射等于"用评测验证评测" |

合计 14+5+3+9+8+4 = **43**，与 `68 − 25 = 43` 一致。

「下次改这份基线时必须同时补」这条是本变更真正想留下的规矩——
`baseline-sync` 修了两份基线的 11 处过期，但没人保证不会有第三次。
让「改基线」和「补映射」绑在一起，是防止重演最省力的办法。

## 八、验收结果

| # | 检查 | 结果 |
|---|---|---|
| 1 | `check_evidence.py --specs` | ✅ MAPPED 25 / BROKEN 0 / UNMAPPED 43，PASS |
| 2 | 负向验证（8 项反证） | ✅ 8/8 与预期一致，脚本会判 FAIL |
| 3 | `openspec validate --specs` | ✅ 9 passed, 0 failed |
| 4 | `openspec validate spec-traceability` | ✅ valid（`skip_specs` 被识别为 INFO，非警告） |
| 5 | pytest | ✅ 164 passed |
| 6 | 探针七条 | ✅ `[check_contracts] PASS` |
| 7 | 键名一致性 | ✅ 25 条键全部与基线标题逐字匹配，无「键已过期」告警 |

第 7 项值得单列：`check_evidence.py` 对"键写错"的处理是
打印「映射键在基线中找不到（键已过期）」，**但不计入 BROKEN、不影响退出码**。
也就是说键名写错会静默通过、那条需求照样 UNMAPPED——比 BROKEN 更隐蔽。
所以这次额外确认了输出里没有任何 `⚠ 映射键在基线中找不到` 行。
