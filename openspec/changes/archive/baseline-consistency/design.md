# 设计：基线自洽与回归防护

## 1. eval 退出码

改 `eval/run_eval.py` 的 `main()` 收尾：

- 门禁适用范围：未传 --only 且未传 --limit 时启用。
不按用例数判断（M1 扩充用例后仍自动生效）。
- 判定顺序：
1. C07 未通过 → `sys.exit(2)`（安全零容忍，独立码）
2. 通过数 < 12 → `sys.exit(1)`
3. 否则 `sys.exit(0)`
- 末行固定打印 `[GATE] PASS <passed>/<total>` 或 `[GATE] FAIL <passed>/<total>`
- 子集运行打印 `[GATE] SKIP (subset)` 并 exit 0

## 2. recall 异常隔离

三个节点各包 try/except，异常时降级而非中断：

```python
try:
    ...原有逻辑...
except Exception as e:
    logger.warning("{} 召回失败，已跳过：{}", "<路由名>", e)
    writer({"stage": "<路由名>召回失败，已跳过"})
    return {"<对应字段>": []}
```

- 字段 → retrieved_columns: []
- 指标 → retrieved_metrics: []
- 取值 → retrieved_values: []
- 不得 raise，不得静默

完成后检索契约 §2 的 status 由「待实现」改为「已实现」。

## 3. status 标注补全

3.1 sql-security.md 四道防线表第 4 行末尾加：[status: 待实现（M1）]
3.2 query-api.md 请求体表中 scope 行末尾加：[status: 待实现（M1）]
3.3 state.py 中 org_scope 注释改为：组织范围（业务范围 biz_scope，非权限辖域）

## 4. 命名澄清

4.1 org-scope-auth.md §2 开头加一句：

> 本节指用户权限辖域（auth_scope），与问题中的业务范围（biz_scope，
> 由 resolve_org 解析、经 scope_hint 注入提示词）是两件事，不得混用。

4.2 retrieval-contract.md §2 的 status 行改为：status: 已实现（2026-12-10，recall 异常隔离）

## 5. exit code 语义（写进 eval-contract 门禁）

| 退出码 | 含义 | 触发条件 |
|---|---|---|
| 0 | 通过 | 全量跑完且未触发下面两条 |
| 1 | 质量回退 | 通过数 < 12（全量时） |
| 2 | 安全红线 | C07（写意图拒绝）未通过 |

门禁适用范围：未传 --only 且未传 --limit。
不按用例数判断——避免 M1 扩充用例后门禁静默失效。
子集运行打印 [GATE] SKIP (subset) 并 exit 0。

## 6. check_contracts.py（四条探针）

新建 data-lx-agent/scripts/check_contracts.py，一次跑完四项，任一失败 exit 1。

输出格式固定：

```
[1/4] gitignore 误伤      ... OK / FAIL（列出被忽略的 .py）
[2/4] 向量点数一致        ... OK（column 72/72, metric 20/20）/ FAIL
[3/4] L0 条款映射         ... OK（10 条已登记）/ FAIL（列出未登记条款）
[4/4] 合并留痕            ... OK（每次都命中 changelog）/ FAIL（列出缺失的变更名）
[check_contracts] PASS / FAIL
```

| 探针 | 做法 | 来历 |
|---|---|---|
| ① gitignore 误伤 | 对 data-lx-agent/app 下所有 .py 执行 git check-ignore；任一命中即 FAIL | models/ 规则曾吃掉 21 个文件 |
| ② 向量点数一致 | Qdrant column 集合点数 == meta.column_info 行数；Qdrant metric 集合点数 == meta.metric_info 中 enabled=1 的行数 | 列向量 ID 未带表名，73 点塌成 70（T0b 修复） |
| ③ L0 条款映射 | 扫 openspec/specs/*.md，提取所有 [L0] 小节标题；与脚本内的映射表比对，缺登记即 FAIL | 检索契约 §2 写「三路缺一不可」但节点无 try/except（审计发现） |
| ④ 合并留痕 | 扫 changes/archive/*/specs/*/ 得到每个归档变更涉及的能力；再扫 specs/<cap>/changelog.md；若某归档变更在对应 changelog 中找不到记录 → FAIL | 漏合并 1 次（semantic-slots） |

映射表按「小节」登记，sql-security 的 [L0] 四道防线拆为 4 条，
故总数为 10（4 + 其余 6 份各 1 条）。

映射表内置（dict），初始内容：

```
"sql-security.md#四道防线·1"          : "eval C07"
"sql-security.md#四道防线·2"          : "validate_sql 单测"
"sql-security.md#四道防线·3"          : "手工：SHOW GRANTS"
"sql-security.md#四道防线·4"          : "待实现（M1）"
"sse-protocol.md#[L0] 核心字段"       : "eval 全量 + 前端解析"
"query-api.md#[L0] 鉴权契约"          : "待实现（M1）"
"conversation-storage.md#[L0] 归属契约": "待实现（M1）"
"org-scope-auth.md#2. [L0] 行级"      : "待实现（M1）"
"retrieval-contract.md#2. [L0] 三路"  : "check_contracts 探针① 60 秒内"
"eval-contract.md#3. 门禁"            : "run_eval 退出码"
```

（实际键名以脚本扫描出的标题为准，若不一致以文件为准并在输出里说明）

不做：不检查条款内容对不对，只检查「有没有对应验证器」。

## 7. 验收命令

```
cd data-lx-agent
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml; echo exit=$LASTEXITCODE
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C06; echo exit=$LASTEXITCODE
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C07; echo exit=$LASTEXITCODE
uv run python -m scripts.check_contracts; echo exit=$LASTEXITCODE
docker stop data-lx-es; uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml --only C04; docker start data-lx-es
```

## 8. 回滚

四处独立可单独 revert。recall 的 try/except 若导致退化，退掉后
检索契约 §2 改回「待实现」。
