# Proposal: 难例评测集（eval-hard-set）

## Why

v1 回归集 26 条达到 100%，但它测的是"元数据写得清不清楚"，不是"模型能不能听懂人话"：

- 17/26 是「X 的 Y 是多少」的标准句式
- 用词全部来自 `meta_config.yaml` 的 description 与 alias
- 时间条件全是显式年份/季度/月份
- 没有一句口语、没有一个歧义、没有一条"该拒绝"的请求

因此需要一个 v2 难例集，度量真实能力边界。两套数字同时报告，才是可信的评测。

## What

| 编号 | 内容 |
|---|---|
| T1 | `eval/cases-hard.yaml`：20 条难例，四类各 5 条 |
| T2 | 扩展 `run_eval.py`：新增 `one_of` 与 `refused` 两种判定，支持 `--file` 指定用例文件 |
| T3 | 首跑 v2 基线，产出 JSON 与控制台报告 |
| T4 | 文档：README 的「评测」节补充 v2 说明与两个基线数字 |

## 底层约束（H1–H4）

### H1 · 难例也要有客观标准
口语化与隐含口径题必须给出**可接受的答案集合**（`one_of`），不能靠人主观判。
集合由 `gold_sql` 用 UNION 产出，运行时计算。

### H2 · 拒绝类必须有硬判据
`refused` 判定：出现 error 或结果为空即通过；**只要返回了数据就算失败**，
因为它意味着系统执行了一条不该执行的查询。

### H3 · 不改 v1
`cases.yaml` 保持不动，作为回归基线；难例写在新文件 `cases-hard.yaml`。

### H4 · 与 v1 共用执行器
只扩展判定与参数，不复制一份 runner。

## 不在范围内
- 不做多轮评测（"那华南呢"类指代）
- 不做并发/性能评测
- 不做 LLM-as-judge

## 验收总纲

```text
1. cases-hard.yaml 恰好 20 条：colloquial 5 / implicit 5 / relative_time 5 / refuse 5
2. run_eval.py 支持 --file 与 one_of / refused 判定
3. 跑 v2 得到基线，JSON 落盘
4. v1 复跑仍为 100%（未被破坏）
5. README 同时记录 v1 与 v2 两个数字
```
