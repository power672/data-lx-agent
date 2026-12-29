# 任务清单

## 一、`check_evidence.py` 的两个可选字段

- [x] `eval_pytest_collects` 支持 `min_tests: N`（断言收集数 ≥ N）
- [x] `eval_pytest_collects` 支持 `node_ids: [str, ...]`
- [x] 元素支持 `test_x` 与 `path::test_x` 两种写法（后者 path 段按后缀匹配）
- [x] `parametrize` 展开算命中（`test_rejects` 的 5 个 `[...]` 形态都算）
- [x] 任一不满足 → BROKEN，报「`path::test_x` 未在收集结果中找到（该文件收集到 N 项）」
- [x] 三个字段都不填时行为与改动前逐字一致
- [x] 字段类型写错判 BROKEN（`min_tests: true` 不能当成 1）

## 二、回填 5 条共享映射的 `node_ids`

- [x] `sql-security#四道防线（纵深防御） [L0]` → 3 个节点
- [x] `sql-security#拦截对象（命中即拒绝，绝不允许执行）` → 1 个节点
- [x] `sql-security#AST 静态校验` → 2 个节点
- [x] `sql-security#行数上限` → 3 个节点
- [x] `sql-security#笛卡尔积拦截` → 2 个节点

## 三、7 条 note 未点名的条目：补说明、不回填

- [x] `org-scope-auth#行级：辖域谓词 [L0]`
- [x] `org-scope-auth#行级注入规则`
- [x] `metric-governance#结构化口径进入检索 payload`
- [x] `metric-governance#口径的向后兼容透传`
- [x] `metric-governance#prompt 中的口径呈现`
- [x] `result-invariants#结果层不变量只标记不阻断`
- [x] `result-invariants#结果层命中的透传不改 outcome`
- [x] 每条补一句「⚠️ note 未点名测试函数，未回填 node_ids；补时先确认是哪几条」

## 四、验收

- [x] 反证 1：删 `test_ensure_limit_appends_for_detail` → 「行数上限」BROKEN（且只它一条）
- [x] 反证 1 后恢复文件，确认 `test_sql_guard.py` 的 git 状态无改动
- [x] 反证 2：`min_tests: 20`（实际 19）→ 「笛卡尔积拦截」BROKEN
- [x] 反证 2 后恢复 `spec_verifiers.yaml`
- [x] `check_evidence --specs` 回填前后均为 44 / 23 / 8 / 75
- [x] 不填新字段的条目行为逐字不变（单测断言完整元组）
- [x] 新建 `tests/test_check_evidence_pytest_collects.py`（14 条；该脚本此前零测试）
- [x] 全量单测 331 → 345 passed
- [x] 八条契约探针 PASS（第⑥ 组要求 AGENTS.md 单测条数 331 → 345，已同步）

## 五、文档

- [x] `AGENTS.md` 守卫单测条数 331 → 345
- [x] `roadmap/11` 那条待升级项标注「已在 pytest-collects-granularity 做掉一部分」
