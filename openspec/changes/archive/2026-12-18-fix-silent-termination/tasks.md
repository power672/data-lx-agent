# Tasks

- [x] 1.1 `query_service.py` 心跳改为 `asyncio.wait` 循环（不取消任务）
- [x] 1.2 `query_service.py` 新增 `_TOTAL_TIMEOUT = 180`，超时推 error 帧
- [x] 2.1 `query_service.py` 收尾补帧也认 `state["error"]`（兜住重试耗尽）
- [x] 3.1 ~~`filter_metric.py` 拆「无身份」与「LLM 剔空」两分支~~ **已回退（2026-12-18）**
- [x] 3.2 ~~`filter_metric.py` 用 `candidates` 区分上游空与 LLM 全否~~ **已回退**
- [x] 3.3 ~~新增 `NO_METRIC_MATCH_MESSAGE`~~ **已回退**
- [x] 4.1 核对既有测试：`test_metric_visibility.py` / `test_clarify_push.py` 均**不改**
- [x] 5.1 审计 outcome 改有限枚举（`rejected/timeout/error/clarify/ok/empty`）
- [x] 5.2 `empty` 结局打 warning（它是「还有静默路径」的 bug 信号）
- [x] 6.1 新建 `tests/test_silent_termination.py`（3 条：路径 1 / 总超时 / 路径 3）
- [x] 6.2 阳性对照（逐条注入旧实现，验证对应测试会红）
  ① 心跳恢复 cancel 语义（把 `asyncio.wait` 循环换回 `asyncio.wait_for`）
     → 只有 `test_heartbeat_does_not_cancel_slow_step` 红
  ② 删掉收尾的 error 补帧（`elif values.get("error")` 那段）
     → 只有 `test_retry_exhausted_emits_error_frame` 红，
       且审计打 `outcome: "empty"` + warning
  复现方式：临时改上述两处 → 跑 `tests/test_silent_termination.py` → 恢复。
  两条均于 2026-12-18 实测通过。

## 回退说明（2026-12-18）

3.1 / 3.2 / 3.3 三条**已回退**，`filter_metric.py` 恢复原状，只在原短路语句上方
留 6 行注释说明为何不能改。

**原因**：明细类问句（C31「订单明细、只要订单号和金额两列」、C33「销售额最高的
前 5 个商品」）本来就不需要任何指标，LLM 把指标全剔是**正常结果**。按 3.1 的写法
会在此处反问 → clarify → 不生成 SQL → 判定为「实际结果缺失」。
实测评测从 36/36 掉到 **34/36**（C31、C33 失败），证据见
`data-lx-agent/eval/results/20261218-143921.json`。

**更根本的原因**：当初判定「LLM 剔空是缺陷」所依据的那次请求，中文在发送时被
编成了 `?`（判据 16），LLM 看到的是乱码才把指标全否掉。
**是测试方法制造的现象，不是系统的缺陷。**

结论：`roadmap/16` §一 的「路径 2」已标注为**已证伪**，该行为不改。

## 范围收窄（2026-12-18）

本变更**只**处理服务层的静默终止问题。以下内容已移出：

- `run_eval.py` 的 `_judge_ranking` 列定位修复 → 移入 `fix-ranking-judge`
- `tests/test_ranking_judge.py`（7 条） → 移入 `fix-ranking-judge`

理由：那是**判据自身的缺陷**（评测工具看错了列），与「系统静默终止」是两个独立的
问题域，混在一个变更里会让验收标准互相污染——本变更的单测数应只反映终止路径的守卫，
不该被评测工具的测试撑大。故本变更单测数保持 **172（169 + 3）**。

## 待办（不在本变更新增）

- 二期：把「终止帧不变式」写进 `sse-protocol` 基线（见 `roadmap/16-流式终止与超时设计.md` §三）
- 重跑评测确认 C31 恢复（`filter_metric` 已回退，但需实测确认明细类问句不再被拦）

> **C33 不在本变更的验收范围内**：它失败的原因是 `ranking` 判据按列位置取名称，
> 不是系统答错（数据与顺序均正确）。见 `fix-ranking-judge`。
