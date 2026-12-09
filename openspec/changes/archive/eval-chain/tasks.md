# 任务：eval-chain

## T1 · 建用例文件
新建 data-lx-agent/eval/cases_chain.yaml，10 条，字段见 design §1。
验收：yaml 解析后 len=10；known_fail 计数=2；C07 无 gold_sql。

## T2 · 扩展 run_eval.py
支持 known_fail、ranking、empty；输出分栏统计。
验收：贴 diff（只应有判定与统计扩展，不改业务）。

## T3 · 跑一轮
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml
验收：贴完整结果表（id / 期望 / 实际 / 通过 / 耗时），护栏 9 条应全绿，known_fail 1 条预期失败。

## T4 · 复跑一轮
再跑一次，记录两次是否一致（LLM 有波动，允许 ±1 条，超出要报告）。
验收：两次结果对照表。

## 完成定义
护栏 9/9、C07 零 sql 事件、known_fail 分栏出现、旧用例未改、app/** 未改。

> 实际执行含 T5–T10（去 aov 列、三处描述细化、三轮复测、门禁定稿），详见 progress.md。
