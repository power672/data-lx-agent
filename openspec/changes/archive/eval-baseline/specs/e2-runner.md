# Spec: E2 评测执行器

## 入口

```powershell
uv run --env-file .env python eval/run_eval.py
# 可选：--only F1,G1 只跑指定用例；--limit 5 只跑前 5 条
```

## 执行流程

```text
初始化客户端（复用 test_agent_e2e.py 的方式）
  ↓
读取 cases.yaml
  ↓
对每条用例：
  1) 用 dw_reader 执行 gold_sql → 期望结果
  2) 组装 DataAgentContext，以 thread_id = eval-{id} 调用 graph.astream
  3) 捕获 sql / result / error / 耗时
  4) 按 judge 规则比对 → pass / fail
  ↓
汇总输出
```

## 判定实现

- `single`：从实际结果中取唯一数值（若多列多行则失败），与期望值比较
- `rows`：期望 {(dim, value)}；从实际结果中识别维度列（非数字列）与数值列，建立同样映射后逐项比对
- `top1`：实际结果第一行的维度值与期望第一行比较
- `empty`：期望为空（0 行或 null）；实际为空数组或全 null 即通过

## 输出

控制台：

```text
总准确率      19/25 = 76.0%
filter        5/5  (100%)
aggregate     4/4  (100%)
group         5/5  (100%)
join          3/4  (75%)
time          2/4  (50%)
edge          0/3  (0%)

失败明细：
  J2  黄金会员的订单量  期望 1250  实际 5000
      SQL: SELECT COUNT(*) FROM fact_order
  T2  2025年11月的订单量  期望 413  实际 5000
  ...
耗时：P50 6.2s / P90 11.4s
```

JSON（`eval/results/YYYYMMDD-HHMMSS.json`）：

```json
{
  "run_at": "2026-12-05T15:00:00",
  "commit": "abc1234",
  "total": 25,
  "passed": 19,
  "accuracy": 0.76,
  "by_category": {"filter": [5,5], "edge": [0,3]},
  "cases": [{"id": "F1", "passed": true, "expected": 111808.4, "actual": 111808.4, "sql": "...", "elapsed": 5.2}]
}
```

## 约束

- 不写 chat 库（直接调 graph，不经 QueryService）
- 不使用 root 执行 gold_sql，用 `dw_reader`
- 单条失败不中断整轮
- 每条独立 thread_id，避免状态互相污染

## 验收标准

- [ ] 25 条一次跑完不崩溃
- [ ] 控制台报告含总准确率、分类、失败明细
- [ ] JSON 落盘且可被 json.load 解析
- [ ] 评测前后 `chat.conversation` 数量不变
- [ ] `--only` 与 `--limit` 可用
