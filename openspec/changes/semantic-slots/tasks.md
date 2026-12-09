# 任务：semantic-slots

## T1 · manifest + 校验脚本

新建 app/agent/graph-manifest.yaml（15 节点，字段 name/reads/writes/invariants）
新建 app/scripts/check_graph_manifest.py

验收：输出「manifest 15 / add_node 15，一致」

## T2 · resolve_org

新建 app/agent/nodes/resolve_org.py，按 design §1.1 §2.2 实现，不调 LLM

验收：华东/湖南/长沙 命中；"火星大区" 未命中且不抛错

## T3 · resolve_time

新建 app/agent/nodes/resolve_time.py，按 design §1.2 §2.1 实现

验收：as_of=20261209 时，上周→W49/20261130-20261206；
本月→2026-12/20261201-20261209；今年→20260101-20261209

## T4 · 接入图与注入

- graph.py 插入两个节点（顺序见 design §5）
- state.py 增加 org_scope / time_range
- add_extra_context 拼注入文本（design §3）
- QuerySchema 增加可选 as_of
- openspec/specs/query-api.md 扩展节登记 as_of 一行（动基线，单独一笔提交）

验收：manifest 校验通过；带/不带 as_of 都能正常出 SSE

## T5 · 评测用例

cases_chain.yaml 增加 C11/C12/C13（gold 见 design §6）
run_eval.py 把 as_of 传给 /api/query

验收：三条单独跑均 PASS

## T6 · 三轮全量

交 12 条护栏 + C09 的通过次数矩阵
C09 达 3/3 则 known_fail 改 false；未达标停下报告，不许改判据

## 完成定义

12 条护栏单轮 ≥11/12 且每条 ≥2/3；C09 转绿；known_fail 归零；
manifest 与 add_node 一致；未识别时行为与变更前完全一致。
