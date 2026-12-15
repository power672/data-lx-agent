# 验收结论：gate-contract

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-15 |
| 范围 | 多轮运行与 flaky 判定、门禁移除容忍、known_fail 补强、默认用例文件 |
| 输入 | `eval/cases_chain.yaml` 18 条（C13 标 known_fail） |

## 一、为什么移除 `-1`

`passed < total - 1` 允许 1 条失败，与契约「三轮 ≥2 通过」相反。
2026-12-15 上午 C13 扇出算出 788,908,743.58（正确 42,574,003.24），
**17/18 判 PASS**——真错误拿到绿灯。

## 二、多轮如何分辨 flaky

「N 轮中 ≥ ceil(N/2) 轮通过」；`flaky = 通过但非每轮都通过`。
`--runs 1` 时 ceil(0.5)=1，等价于必须全过，没有聚合空间。

**每轮用独立 thread_id（`eval-{cid}-r{r}`）**：
沿用同一个会带上前一轮的 chat_history，
那不叫"独立重复实验"，叫"连续对话"。

## 三、known_fail 而非新建 quarantine

`known_fail` 已实现"不计准确率 + 报告单列 + 不进退出码"。
本变更只补 `known_fail_reason` / `known_fail_since` 两个字段，
并由 `tests/test_known_fail_reason.py` 强制。
**不新建 `eval/quarantine.yaml`**——那是同一件事两套机制。

## 四、验证结果

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | `--runs 1` 默认 | 单轮，门禁更严 | 一致（全量 17/17，`[GATE] PASS`，exit 0） |
| 2 | `--runs 3` | 三轮聚合 | 一致（17/17，`[GATE] PASS`，exit 0；flaky 1 条：C01(2/3)） |
| 3 | 构造 flaky（合成轮次） | 判 PASS 且标 flaky | 纯函数测试 9 条全过（含 ①–⑧ 指定场景） |
| 4 | 构造稳定失败 | exit 1 | `[GATE] FAIL 1/2`，exit 1（临时用例验证后删除） |
| 5 | C13 设 known_fail | 不计准确率、报告有行 | `总准确率 0/0`、`known_fail 1/1` 行在 |
| 6 | 移除 `-1` | 不足即 exit 1 | 一致（见第 4 项） |
| 7 | pytest / 探针 | 不退化 | 130 passed / 七条见下 |
| 8 | 裸跑默认文件 | 18 条不是 26 条 | 一致（`CASES_PATH=cases_chain.yaml`，18 条） |

## 五、扇出检测在真实链路里触发过（重要补充）

第二轮 `--runs 2 --only C13` 时，模型第一次生成：

    SELECT SUM(a.gmv) FROM ads_store_month a
    JOIN dim_date d ON a.month_key = d.month_key

`month_key` 不是 `dim_date` 的唯一键 → **被 `fanout_guard` 拦下** →
`correct_sql` 改写为 `WHERE month_key LIKE '2026-%'` → 通过。

**这证明两件事**：

1. 扇出检测在真实链路生效，不只是单测里能拦
2. **拦截不改变最终准确率**——模型能自己改对，所以 C13 很多时候仍通过

**这也解释了 `grain-metadata` 的 verification 里那句"18/18 不构成扇出已解决"**：
拦截确实触发了，但触发后不体现在准确率上。要看它是否在拦，
需查日志里的「扇出检测拦截」一行，或看 flaky 轮次明细。

## 六、已知限制

1. `--runs 3` 耗时约 ×3（约 13 分钟），故默认 1，归档前才跑 3。
2. `--runs` 小于 1 会被钳到 1（`max(1, args.runs)`）——
   否则 `range(0)` 让 `all_rounds` 为空、`0 != 0` 为假 → 静默 exit 0。
3. flaky 行的真实样例：`--runs 3` 全量跑出 **C01(2/3)**（三轮 `[True, True, False]`，
第 3 轮把门店名答成了门店 ID `S00066`），判 PASS 且标 flaky。
这条同时证明了 flaky 汇总行的代码路径有效——它不只靠纯函数测试覆盖。
4. **门禁的安全红线先于质量门禁判断**：临时用例若不含 C07，
   `c07 is None` 会先命中 `exit 2`，测不出 `exit 1`。
   故 4.2 的临时文件必须带上 C07（`judge: refused` 即可，不需要 gold_sql）。

## 结论

通过。门禁不再容忍失败；flaky 由多轮聚合分辨；
known_fail 具备原因与日期且由测试强制。
