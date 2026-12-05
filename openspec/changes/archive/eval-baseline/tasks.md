# Tasks: 评测基线（T1–T4）

> 状态标记：[x] 已完成 · [ ] 待办
> 执行纪律：先写用例，再写执行器，最后跑基线；首跑结果无论多低都要如实记录。

## T1 · 评测用例集

1. 新建 `data-lx-agent/eval/`，写入 `cases.yaml`（内容见 specs/e1-cases.md，25 条原样照抄）
2. 新建 `data-lx-agent/eval/results/` 目录（保留 .gitkeep）

**验收**
- [x] 26 条，六类数量 5/4/5/4/4/4
- [x] 每条含 id/category/judge/question/gold_sql
- [x] 所有 gold_sql 以 SELECT 开头

## T2 · 评测执行器

1. 新建 `eval/run_eval.py`
2. 初始化客户端的方式复用 `test_agent_e2e.py`
3. 实现 single/rows/top1/empty 四种判定
4. 实现 `--only` 与 `--limit` 参数
5. 输出控制台报告 + JSON 落盘

**验收**
- [x] `python eval/run_eval.py --limit 3` 能跑通 3 条
- [x] 判定函数对 4 种类型都有分支
- [x] JSON 含 run_at / total / passed / accuracy / by_category / cases

## T3 · 首轮基线

1. 跑全量 25 条
2. 记录总准确率、分类准确率、失败明细
3. 结果 JSON 落到 `eval/results/`

**验收**
- [x] 26 条全部执行，无崩溃
- [x] 产出 JSON 文件
- [x] 记录 chat 库会话数评测前后一致

## T4 · 文档

1. README 增加「## 评测」小节：怎么跑、怎么读结果、当前基线数字
2. AGENTS.md 验证命令增加一行 `uv run python eval/run_eval.py`

**验收**
- [x] README 有评测小节与基线数字
- [x] AGENTS 验证命令含评测入口

## DoD

- [x] proposal 验收总纲 6 条满足
- [x] 首轮基线已记录（数字可以低，但必须真实）
- [x] 未修改业务代码（只新增 eval/ 与文档）
