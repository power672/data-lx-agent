# Tasks

补 `openspec/spec_verifiers.yaml` 的 25 条映射（query-api 8 + sse-protocol 6 + org-scope-auth 11）。
不修改任何基线、不修改任何代码。

## 1. 建变更骨架

- [x] 1.1 `.openspec.yaml`：`schema: spec-driven` + `skip_specs: true`
      本变更只增不改，`specs/` 下没有 delta 可归档。

- [x] 1.2 `proposal.md`：Why 三要点（漂移无守卫 / 无法判实现 / 无法反查影响面）

## 2. 补 25 条映射

前置：`key` 必须与 `spec.md` 里 `### Requirement:` 后的标题**逐字一致**
（含 `[L0]`/`[L1]`/`[L2]` 与全角括号）。键写错不会报 BROKEN，会报
「映射键在基线中找不到（键已过期）」，且那条需求照样 UNMAPPED——比 BROKEN 更隐蔽。

- [x] 2.1 query-api 8 条
      接口定义 / 鉴权契约 [L0] / 请求体契约（QuerySchema） / 多轮对话契约（thread_id） /
      跨域（仅本地调试） [L2] / 生命周期契约 / 中间件契约 / 验收标准（基线）

- [x] 2.2 sse-protocol 6 条
      传输协议 / 核心字段（4 个，平级互斥，每个 chunk 仅含其一） [L0] /
      扩展字段登记表 [L1] / 文案 [L2] / 前端解析契约 / 验收标准（基线）

- [x] 2.3 org-scope-auth 11 条
      角色与辖域 / 行级：辖域谓词 [L0] / 列级：投影裁剪 [L1] /
      指标级：不可见即不召回 [L1] / 越权用例（进评测 L6，全部必须拦截） /
      验收标准 / 与其它基线的关系 / 身份与辖域解析 / 越界问询显式拒绝 /
      行级注入规则 / 致命错误不可被覆盖

- [x] 2.4 共用证据在 `note` 里写明
      两对重复是**真实**的（一条测试确实能同时验证两条需求），但不注明会让
      读者以为有两个独立证据：
      · `行级：辖域谓词 [L0]` 与 `行级注入规则` 共用 `test_inject_scope.py`（6 条）
      · `鉴权契约` 与 `身份与辖域解析` **不共用**——前者测 token 解码（`test_auth.py`），
        后者测解码之后辖域解析失败的分支（`resolve_scope.py`）。用户原任务提示
        "第 23 与 19 重复"，核对后确认方向相反：两者本就不是同一件事，故拆开。

- [x] 2.5 证据逐条实跑核验，不照抄建议
      每条 `path` / `contains` 都实际 grep 过；`pytest_collects` 的 6 个目标
      逐个跑 `--collect-only` 确认 >0 条。发现不成立的**改证据不改需求**。

## 3. 验收

- [x] 3.1 `uv run python scripts/check_evidence.py --specs`
      期望 MAPPED 25 / BROKEN 0 / UNMAPPED 43（68 − 25）

- [x] 3.2 负向验证：证明 25 条 MAPPED 不是假绿
      构造 8 个 check（不存在的文件 / 文件里没有的串 / 空目录 collect /
      未知 check 类型 / manual / 正常项），确认每一类的 `eval_check` 返回值
      与预期一致——即脚本**真的会判 FAIL**。

- [x] 3.3 `openspec validate --specs`（基线未改，应仍 9 passed）
- [x] 3.4 `openspec validate spec-traceability`
- [x] 3.5 pytest 不退化
- [x] 3.6 探针七条不退化

## 4. 写 verification.md

- [x] 4.1 强度分布表用**实测数字**，不用估的
- [x] 4.2 写明「traceability ≠ verification」及 `pytest_collects` 只收集不执行
- [x] 4.3 记录 5 处「基线写了、实现没有」的真实缺口（不在本变更修）
- [x] 4.4 写明剩余 43 条的延后触发条件
