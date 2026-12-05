# Tasks: 难例评测集（T1–T4）

## T1 · 难例用例集

1. 新建 `data-lx-agent/eval/cases-hard.yaml`（内容见 specs/h1，20 条原样照抄）

**验收**
- [x] 20 条，四类各 5
- [x] refuse 类 gold_sql 全为 null

## T2 · 判定扩展

1. `run_eval.py` 增加 `--file` 参数（默认 cases.yaml）
2. 实现 `one_of` 与 `refused`
3. refused 用例跳过 gold_sql

**验收**
- [x] `--file eval/cases-hard.yaml --limit 3` 能跑
- [x] v1 复跑仍 100%

## T3 · v2 首跑

1. 跑全量 20 条
2. 记录总准确率、分类准确率、失败明细

**验收**
- [x] 20 条全部执行
- [x] JSON 落盘
- [x] 失败明细含生成的 SQL

## T4 · 文档

1. README「评测」节补充 v2：命令、两个基线数字、结论
2. AGENTS 当前状态补充 v2 基线（跑完后）

**验收**
- [x] README 同时有 v1 与 v2 数字
- [x] 说明 v2 的定位（暴露短板，不是回归）

## DoD

- [x] proposal 验收总纲 5 条满足
- [x] v1 未被破坏
- [x] v2 基线如实记录（三次 15/14/12，均值 68.3%，区间 60~75%，不美化）
