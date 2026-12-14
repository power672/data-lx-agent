# Tasks

## 1. 角色词表统一（前置）

- [x] 1.1 `eval/principals.yaml` 四个 persona 的 role 改为基线词表
- [x] 1.2 `scripts/mint_token.py` 的文档示例改用新词表
- [x] 1.3 `tests/test_auth.py` 中断言 role 的用例同步
- [x] 1.4 跑全量评测确认 16/16 且数值不变

## 2. 指标级可见性

- [x] 2.1 `filter_metric` 按 role ∩ visible_roles 过滤
- [x] 2.2 部分不可见：剔除，并把被剔指标名写入 state
      —— 写入 `state.dropped_metrics`，同时 `logger.info` 留痕
- [x] 2.3 全部不可见：返回 `clarify`，不生成 SQL
- [x] 2.4 单测：franchisee 被剔、hq 全见、全不可见走 clarify

## 3. 列级投影裁剪

- [x] 3.1 新建 `app/agent/scope_columns.py`：按 role 求该裁的列
- [x] 3.2 `execute_sql` 在推 result 前裁剪，并先推 `scope_notice`
- [x] 3.3 单测：franchisee 被裁且推 notice、hq 不裁不推

## 4. SSE 登记

- [x] 4.1 delta 里 MODIFIED `扩展字段登记表`，加 `scope_notice` 一行
      （本批追加 `clarify` 行与 Scenario `澄清与错误区分`）

## 5. 评测

- [x] 5.1 新增 C17：franchisee 问自有品牌占比 → 澄清
      （实际召回名 private_label_share；指标级拒绝，判据=收到 clarify 帧且无 result 帧）
- [x] 5.2 新增 C18：area_cs 问长沙成本 → 列级拒绝
      （不受理「franchisee 查含 cost_price 的结果」原计划：franchisee 辖域为深圳，
       问长沙先被辖域守卫拦下，测不到列级；改用 area_cs 分离行/列两个变量）
- [x] 5.3 现有 16 条数值逐条不变

## 6. 验收

- [x] 6.1 proposal 的 8 条验收逐条跑通
      （第 2/4 条走 SSE 实测；第 3 条 hq 正常返回 7 店占比；
       第 5 条因 LLM 账户 402 余额耗尽，改用真实数据直调裁剪函数取证：
       hq 不裁不推 scope_notice，area_cs 裁 total_cost 且推 scope_notice）
- [x] 6.2 探针六条 + 自检 PASS
      （新增 tests/test_clarify_push.py 7 条，补上「推帧代码本身」的观测缺口；
       同步 AGENTS.md / README.md / roadmap/README.md 用例数 16→18）
- [x] 6.3 `openspec validate scope-l1` 通过
