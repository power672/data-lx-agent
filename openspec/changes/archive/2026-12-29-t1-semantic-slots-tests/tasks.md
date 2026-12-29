# 任务清单

## 一、两处文档修正（先做，否则后面的测试会照着错的写）

- [x] 全仓 `detect_time` → `parse_time`
  - [x] `roadmap/11` 4 处（:135 / :141 / :175 / :333）
  - [x] `spec_verifiers.yaml` semantic-slots 段注释
  - [x] `TEMP-work-plan.md:93`
  - [x] `archive/` 下 6 处**不改**（铁律：归档即历史）
  - [x] `roadmap/11:175` 加注：「原名 `detect_time` 系笔误，实际函数为 `parse_time`」
  - [x] 同处更正「零单测」这个说法（见 proposal 的「证据」节）
- [x] `semantic-slots/spec.md` 的 Scenario 4 走 delta 重写
  - [x] ⚠️ **标题无法改名**：`openspec 2.2.0` 的 `MODIFIED` 禁删禁改名（见下条）
  - [x] 标题逐字保留「组织优先于门店」，实质内容按真实行为重写
  - [x] 正文 5 条 GIVEN / WHEN / THEN / AND×2
  - [x] 写明「门店名不参与匹配，`detect_org` 的候选集只来自 dim_org」
  - [x] 写明「『组织优先于门店』不是被比较的优先级」
  - [x] 正文里加引用块说明「标题是旧措辞、为何没能改」，避免下一个人再踩
  - [x] delta 的 `### Requirement:` 标题与基线逐字一致（否则 archive 拒绝）
  - [x] `openspec validate --strict` 通过
- [x] 三条改法逐一实测（结论写进 roadmap/11 待升级项）：
  - [x] `MODIFIED` 丢旧名 → `ERROR: omits scenario(s) the current spec still has`
  - [x] `REMOVED` + `ADDED` 同名需求 → `ERROR: present in both ADDED and REMOVED`
  - [x] `RENAMED Requirements` → 只有需求级语法，无 Scenario 级
  - [x] 唯一可行：保留旧标题 + 重写正文（已采用）

## 二、真实 fixture

- [x] `tests/fixtures/dim_org_l2_l4.json`：45 行，从 `dw.dim_org` dump
- [x] 查询与 `ORG_QUERY` 同源（`WHERE level BETWEEN 2 AND 4`），加 `ORDER BY level, org_id` 保证可复现
- [x] 校验 level 分布：2 = 5 / 3 = 15 / 4 = 25
- [x] **不手写**：path 若由人编，测试与断言出自同一只手

## 三、12 条测试（`tests/test_semantic_slots_scenarios.py`）

9 条 1:1 对应 Scenario：

- [x] `test_scenario_大区` → `path_prefix="/HQ/R01/"`，level=2
- [x] `test_scenario_省区` → `path_prefix="/HQ/R03/R03-P07/"`，level=3
- [x] `test_scenario_城市` → path 以 `/R03-P07-长沙/` 结尾，level=4
- [x] `test_scenario_组织名匹配只在dim_org内进行` → `matched_by=="org"`
      + 去掉长沙后解析不出 + 源码无 `dim_store`
- [x] `test_scenario_组织未识别` → None
- [x] `test_scenario_上周` → week / `2026-W49` / 20261130 / 20261206
- [x] `test_scenario_本月` → month / `2026-12` / 20261201 / 20261209
- [x] `test_scenario_年初至今` → 「今年」与「年初至今」两个词都测
- [x] `test_scenario_时间未识别` → None（用真不含时间指称的问句，避开 `_ABS_MONTH_RE`）

3 条真实行为（每条 docstring 说明为什么必须加）：

- [x] A `test_同名组织跨level取level小者_上海` → 省区（level 3）
- [x] B `test_多组织只解析第一个_华东华南` → 只返回华东
- [x] C `test_上个月不是上月_词表不含上个月` → None + `上月` 正向对照

## 四、映射与登记

- [x] `semantic-slots#组织范围解析`：UNMAPPED → MAPPED，`node_ids` 7 个
- [x] `semantic-slots#相对时间解析`：UNMAPPED → MAPPED，`node_ids` 5 个
- [x] `roadmap/11` 加待升级项：多组织只解析第一个
- [x] `roadmap/11` 加待升级项：`as_of` 恒为 None

## 五、验收

- [x] 12 条测试全绿
- [x] 反证：`(-len, level)` → `(-len, -level)`，确认哪几条红
- [x] 三态：UNMAPPED 8 → 6，MAPPED 44 → 46，合计仍 75，BROKEN 0
- [x] 八条探针全 PASS
- [x] `git status` 无意外改动

## 明确不做

（本节**不用复选框**：探针④ 会把 `- [ ]` 一律算作「未完成」。先例见
`archive/2026-12-24-frontend-sse-test/tasks.md` 同一节。）

- 归档 —— 留给下一轮
- git 写操作
- 改 `archive/` 下的任何文件
- 给节点层（`resolve_org` / `resolve_time`）写 mock 测试（理由见 proposal）
- 修「多组织只解析第一个」—— 本变更只钉住行为，不修
- 修「`as_of` 恒为 None」—— 同上，只登记
- 修「同名跨 level」的规格 —— 现状是取 level 小者，spec 仍无规定
