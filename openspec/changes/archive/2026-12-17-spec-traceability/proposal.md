# Proposal: spec-traceability

## Why

`openspec/specs/` 下 9 份基线共 **68 条 Requirement，其中 0 条有验证器映射**
（`spec_verifiers.yaml` 只有 `mappings: {}` 骨架）。这不只是"少了张表"，它带来三个具体后果：

**① 基线内容没有任何自动校验，已经漂移过两次。**
`eval-contract` 写着「13 条护栏用例、5 类判定器」，实际是 37 条、9 类；
`metric-governance` 写着「20 启用 / 4 停用」，实际是 17 / 7。这两处
刚由 `baseline-sync` 修掉，但**修的是症状**——根因是没有任何东西在基线说谎时报警。
探针⑥ 守的是 AGENTS / README / roadmap 的 12 组数字，**基线不在它的校验范围内**。
同样的漂移还会再发生一次。

**② 无法回答"这条需求真的实现了吗"。**
现在唯一的答案是去读代码。基线是对外承诺，承诺与实现之间没有可执行的连接。
`check_evidence.py --specs` 早就写好了（M1b 阶段就存在），一直在等这份映射。

**③ 无法回答"改了这条需求，哪些测试要跟着改"。**
反向查询完全缺失。改一条 requirement 时，没人知道哪个 `test_*.py` 会变红、
哪个评测用例会失守——只能全量跑一遍再猜。

**契约说谎比文档说谎严重**：文档写错了是内部误导，契约写错了是对外违约。
所以先补最外层的三份（用户可见的接口、协议、权限），而不是一次补完 68 条。

## What Changes

**只增不改**：不修改任何基线的 requirement，只在 `openspec/spec_verifiers.yaml`
里补「需求 ↔ 证据」映射。因此本变更 `skip_specs: true`。

本轮补 **25 条**：

| 基线 | 条数 | 为什么先补它 |
|---|---|---|
| `query-api` | 8 | 对外接口。前端、评测、第三方都按它调 |
| `sse-protocol` | 6 | 对外协议。字段变了前端全崩，四字段互斥是硬约束 |
| `org-scope-auth` | 11 | 安全边界。越权是唯一"错了就是事故"的一类 |
| **合计** | **25** | 剩 43 条按触发条件延后（见下） |

**剩余 43 条的延后条件**（不是"以后再说"，是写明何时必须补）：

- `metric-governance`（14 条）、`retrieval-contract`（5 条）、`semantic-slots`（3 条）：
  **下次改这三份基线时**必须同时补映射——否则就是重演"改了契约没人守"。
- `sql-security`（9 条）：等 `sql_guard.py` 的测试收敛后补；当前拦截逻辑分散在
  `validate_sql` / `sql_guard` / `inject_scope` 三处，一条 requirement 对不上一个文件。
- `conversation-storage`（8 条）：已有 `test_owner_scope.py`，但归属/读取/写入/API
  四类契约混在一个文件里，拆分后再补才有意义。
- `eval-contract`（4 条）：它约束的是评测自身，映射等于"评测验证评测"，价值低。
- `*#验收标准`、`*#已知边界`、`*#与其它基线的关系`：多为汇总项或纯文档，
  已在 25 条里按需标 `manual`，其余同类不再重复登记。

## 关于"证据强度"的诚实说明

**这套映射证明的是「证据存在」（traceability），不是「需求被满足」（verification）。**

`pytest_collects` 只跑 `--collect-only`，**不执行**——一条需求映射到测试文件，
只说明"有人为它写过测试"，不说明"测试现在是通过的"。
`file_contains` 只证明代码里出现过这个字面，不证明行为正确。

实测分布（25 条）：

| 类型 | 条数 | 强度 |
|---|---|---|
| `pytest_collects` | 6 | 中（有测试文件，但不执行） |
| `file_contains` | 15 | 弱（只有字面） |
| `manual` | 4 | 无（不自动校验） |

也就是说：**15 条（60%）只有字面证据，4 条（16%）没有判据**，
真正摸到行为回归的只有 6 条（24%）。这个分布不好看，但它是**真实分布**——
把它写成好看的样子才是问题。

## 补的过程中发现的真实缺口（不在本变更修，但要记下来）

补映射不是抄路径，是一条条去核"证据是否真的成立"。核对过程中发现 5 处
**基线写了、实现没有**的地方。这些不是映射的问题，是基线的问题：

1. **`QuerySchema` 里没有 `scope` 字段。** 基线字段表列了 4 个（query / thread_id /
   scope / as_of），实现只有 3 个。全仓 grep `子集|subset|issubset` 在代码里零命中
   （命中的全是文档与评测 `--only` 的无关用法）。「scope 必须是身份辖域的子集」
   这条约束**没有实现**。
2. **`allow_origins=["*"]` 无生产分支。** 基线要求"生产必须配置白名单"，
   `main.py:21` 是硬编码通配，没有 `APP_ENV` 判断。生产部署会照带通配。
3. **越权用例 10 条 vs 评测 5 条。** 基线列了 10 条越权用例表，
   `cases_chain.yaml` 里 `category: scope` 只有 5 条（C14–C18）。
4. **`request_id` 零测试。** 「同一请求全链路同一 id」没有任何断言，
   `tests/` 下 grep `request_id` 零命中。
5. **前端零测试。** `useSSE.ts` 是 SSE 契约的真正执行点（四字段分派、`\n\n` 切块、
   未知字段兜底），但 `find` 无任何 `*.test.*` / `*.spec.*`。

这 5 处按"证据成立"的原则**如实写进 YAML 的 `note`**，不为了好看而挑一个能过的
字面糊过去。是否修、何时修，由 Owner 决定（见 verification 第六节）。

## Impact

- 受影响文件：`openspec/spec_verifiers.yaml`（唯一被改的文件）
- 新增目录：`openspec/changes/spec-traceability/`
- 不影响任何代码、任何基线、任何测试
- `check_evidence.py --specs` 退出码从 0（0 条映射，全 UNMAPPED）变为 0
  （25 MAPPED / 0 BROKEN / 43 UNMAPPED）——**退出码不变，但含义变了**：
  以前是"没映射所以不报错"，现在是"25 条真验过、0 条坏"。
