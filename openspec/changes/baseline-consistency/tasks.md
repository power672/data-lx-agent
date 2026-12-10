# 任务：基线自洽与回归防护

## T1 · eval 退出码

改 eval/run_eval.py 的 main() 收尾：按 design §1 与 §5 实现，
末行打印 [GATE]，子集运行打印 SKIP。

验收：全量 → exit 0；--only C06 → exit 0 + SKIP；--only C07 → exit 2。

## T2 · recall 异常隔离

三个节点各包 try/except，按 design §2 降级为 warn + stage + 空列表。

验收：停 ES 后跑 C04，出现「取值召回失败，已跳过」，仍返回结果。

## T3 · status 与命名

按 design §3 §4 补两处 status、改 org-scope-auth §2 说明、改 state.py 注释、
改 retrieval-contract §2 的 status。

验收：grep 确认 4 处均已落地。

## T4 · check_contracts.py

按 design §6 实现三条探针，输出格式固定。

验收：三条全过 → exit 0；人为造一个未登记 L0 → 探针③ 失败 exit 1。

## T5 · 全量验证

跑 design §7 的五条命令。

验收：13/13 不退化；退出码符合预期；探针全过。

## 完成定义

五条验收全过；13 条护栏不退化；8 份基线中所有 [L0] 均有映射登记。
