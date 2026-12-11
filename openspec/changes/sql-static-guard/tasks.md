# 任务：SQL 静态守卫（M1a）

> 前置：`proposal.md`。本变更只做**静态判定**，不做辖域注入（M1b / R09 本体）。
> 依赖：`sqlglot`（mysql 方言）需进 `pyproject.toml`，不能只装在 `.venv` 里——
> 上一轮实验用 `uv pip install` 装的包不进锁文件，`uv sync` 会被清掉。

## 1. 依赖与骨架

- [ ] 1.1 `uv add sqlglot`，确认 `pyproject.toml` 与 `uv.lock` 同时变更
- [ ] 1.2 新建 `app/agent/sql_guard.py`，暴露单一入口 `check_readonly(sql) -> tuple[bool, str]`（第二项为拒绝原因，便于日志与 SSE `error`）
- [ ] 1.3 模块内固定 `dialect="mysql"`，不按运行期探测

## 2. 七条规则

- [ ] 2.1 G1 `parse()` 失败 → 拒绝（返回 `解析失败: <异常摘要>`）
- [ ] 2.2 G2 `len(statements) != 1` → 拒绝
- [ ] 2.3 G3 顶层节点 ∉ {Select, Union, Subquery} → 拒绝
- [ ] 2.4 G4 `walk()` 命中 Insert/Update/Delete/Drop/Create/Alter/Truncate/Command → 拒绝
- [ ] 2.5 G5 `into` 存在，或 `locks` 非空 → 拒绝
- [ ] 2.6 G6 函数名 ∈ {sleep, benchmark, load_file, get_lock} → 拒绝（大小写不敏感）
- [ ] 2.7 G7 所有 `Table` 的表名 ∈ dw 表白名单 → 否则拒绝；白名单复用现有 `filter_table` 口径，不另造一份

## 3. 接入现有链路

- [ ] 3.1 `sql_utils.is_readonly_sql()` 改为：正则预筛（1a）通过后再调 `check_readonly`（1b）
- [ ] 3.2 保持函数签名与布尔返回值不变，避免调用方（`execute_sql` 节点）改动
- [ ] 3.3 拒绝原因写 `logger.warning`，不新开 SSE 字段（E2 约束：新字段须先登记）

## 4. 单测

- [ ] 4.1 新建 `data-lx-agent/test_sql_guard.py`（仓库当前无 `tests/` 目录，侧栏平铺）
- [ ] 4.2 7 条危险语句逐条断言 `False`（多语句、CTE+DELETE、INTO OUTFILE、FOR UPDATE、SLEEP、LOAD_FILE、mysql.user）
- [ ] 4.3 `(SELECT 1) UNION (SELECT 2)` 断言 `True`（修现有误伤）
- [ ] 4.4 加载 `eval/cases_chain.yaml` 中 12 条 gold SQL（C07 无 gold），逐条断言 `True`
- [ ] 4.5 空串、纯注释、纯空白、Markdown 围栏包裹 各一条断言
- [ ] 4.6 顺手核对：基线"13 用例已验证"此前并无对应测试文件，本任务是首次真正落地，需在该行如实修正

## 5. 基线同步

- [ ] 5.1 `sql-security/spec.md` 第 1 道防线补"AST 结构校验"职责，注明 1a/1b 两级
- [ ] 5.2 `sql-security/spec.md` 新增 Scenario：静态守卫无法解析或无法判定时 → 拒绝执行（fail-closed）
- [ ] 5.3 `sql-security/spec.md` 验收清单补一条"解析失败不放行"，并修正第 81 行"13 用例已验证"的虚账
- [ ] 5.4 确认 `[status: 待实现（M1）]` 只从此变更覆盖的条目上摘除，第 4 道防线（辖域）标注**保持不变**

## 6. 验收

- [ ] 6.1 `uv run python -m pytest data-lx-agent/test_sql_guard.py -v` 全绿
- [ ] 6.2 `uv run python test_agent_mock.py` 两条既有测试不退化
- [ ] 6.3 `uv run --env-file .env python eval/run_eval.py` 13/13 不退化，退出码 0
- [ ] 6.4 `uv run python scripts/check_contracts.py` 六条探针全过
- [ ] 6.5 `verification.md` 记录：7 条拦截、12 条放行、eval 前后对比数字

## 完成定义

七条规则全部落地且有正反例；13 条 gold SQL 中 12 条零误伤；解析失败一律拒绝；
既有 mock 测试与评测零退化；基线三处同步完成；第 4 道防线标注未被误摘。