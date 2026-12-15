# Tasks

## 1. 脚本骨架

- [x] 1.1 新建 `scripts/check_properties.py`，读 `eval/cases_chain.yaml` 的 `gold_sql`
- [x] 1.2 `gold_sql` 数为 0 或 ≠ 17 → 报错退出，不静默跳过
- [x] 1.3 注入后须先断言 SQL 里确实出现了 `store_id IN`，否则判注入未生效

## 2. 三条性质

- [x] 2.1 性质一：注入全部门店（100 个）→ 与原结果逐值相等（比对前排序）
- [x] 2.2 性质二：受限身份 → 结果门店标识 ⊆ `store_ids`（聚合类改判手工条件）
- [x] 2.3 性质三：`area_cs` 跑 C18 → 执行前拒绝且文案点名 `cost`

## 3. 阳性对照（必做）

- [x] 3.1 注入改成 S99999 → 性质一 FAIL
- [x] 3.2 `store_ids` 人为扩大 → 性质二 FAIL
- [x] 3.3 性质三改用 `hq_admin`（含 cost）→ 性质三 FAIL（未拒绝）

## 4. 接入

- [x] 4.1 `tools.py` 增加子命令 `properties`
- [x] 4.2 `test_tools_cli.py` 的登记断言自动覆盖（无需改测试，但需确认通过）
- [x] 4.3 AGENTS.md 验证命令加一行

## 5. 验收

- [x] 5.1 proposal 的 7 条验收逐条跑通
- [x] 5.2 pytest 102 不变

> **不要在 tasks.md 里放「归档」与「归档后才成立」的项。**
> 归档动作执行时 tasks.md 正在被冻结；归档后它进 archive/，不可手改。
> 这类项永远勾不上，会留下「0/N」的假记录
> （`retire-status-markers` 就是 0/13）。
>
> 本变更原有两个这样的项（「探针七条 PASS」「归档」），已删除，
> 改记在 `verification.md` 的「归档后必做」一节，由 Owner 归档后执行。
