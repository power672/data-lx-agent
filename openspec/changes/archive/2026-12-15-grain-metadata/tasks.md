# Tasks

## 1. 声明粒度

- [x] 1.1 新建 `data-lx-agent/conf/grain.yaml`，14 张表各一条
      （含 grain 与 unique；事实来源见 proposal 末表）
- [x] 1.2 加测试 `tests/test_grain_yaml.py::test_unique_matches_db`
      从 information_schema.statistics 读 non_unique=0 的唯一键，逐表比对
      验收：故意改错一张表的 unique → 测试必须 FAIL

## 2. 扇出检测

- [x] 2.1 新建 `app/agent/fanout_guard.py`
      接口 `detect_fanout(sql: str) -> list[str]`（返回警告清单，空表示无问题）
      判定：每个 JOIN 的右表 + 连接键；连接键 ⊄ 右表 unique → 警告；
            右表未声明 → 警告
- [x] 2.2 单测 `tests/test_fanout_guard.py`，至少 6 条：
      ① 不 JOIN → 空
      ② 按唯一键 JOIN → 空
      ③ 按非唯一键 JOIN（category_l1）→ 有警告
      ④ `JOIN dim_date ON month_key` → 有警告且点名 dim_date
      ⑤ 未声明的表 → 有警告
      ⑥ 复合键只给一部分（`ON store_id` 对 ads_store_month）→ 有警告

## 3. 接入

- [x] 3.1 `validate_sql` 在 AST 守卫之后、EXPLAIN 之前加扇出检查
      命中 → `return {"error": ...}`（不用 fatal_error，保持可重试语义）
- [x] 3.2 端到端：造一条 C13 形态的错误 SQL 走图 → 被拒，
      文案含「扇出」与表名

## 4. 验收

- [x] 4.1 proposal 的 7 条验收逐条跑通
- [x] 4.2 17 条 gold_sql 零误杀（复用预演脚本）
- [x] 4.3 pytest / 探针七条 / 自检
- [x] 4.4 全量评测，记录结果并写明"被拒"与"数值错"的区别
- [x] 4.5 同步 AGENTS.md 的 `# 守卫单测（N 条）`
      当前 106，实现后为 106 + N（N = 本次新增的测试条数，
      以 `pytest --collect-only` 的实际输出为准）
      探针⑥ 会从 AGENTS.md 抽这个数并与 pytest 收集数比对，不改必红
