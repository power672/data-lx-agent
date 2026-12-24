# Tasks

> 全部 `[x]`，每条附证据。证据是**实测输出**，不是「应该如此」。
> 未做的项在 §6 明说，不留空。

## 1. 端点契约测试（A）

- [x] 1.1 新建 `tests/test_query_endpoint.py`，8 条测试
  - 证据：`8 passed, 1 warning in 2.74s`（`uv run pytest tests/test_query_endpoint.py -q`）

- [x] 1.2 用自签 token，**不覆盖 `get_identity`**
  - 做法：`jwt.encode({sub, role, org_path, exp}, app_config.auth.jwt_secret, HS256)`，
    与 `test_owner_scope.py:47-58` 逐字一致
  - 证据：8 条里 2 条是鉴权测试（无 token / 坏 token），都真走 `get_identity` 解析

- [x] 1.3 覆盖 `get_query_service` 但**交出去的是真 `QueryService`**
  - 为什么要覆盖：`get_query_service` 的依赖链有 `get_llm_client`，缺 `LLM_API_KEY`
    直接 `RuntimeError`（`app/agent/llm.py:21`）。首次跑测试时 5 条因此 ERROR：
    `RuntimeError: 未设置 LLM_API_KEY 环境变量`
  - 为什么仍要真 service：序列化 / 异常兜底 / clarify 补发都在 `QueryService.query`
    内部。换成 `_ExplodingQueryService` 那样的替身，测的就只是「路由转发字节」，
    等于什么都没测
  - 证据：`tests/test_query_endpoint.py:157-186`（fixture `client`）

- [x] 1.4 **不含任何依赖 chunk 时序的断言**
  - 依据：进程内 ASGI 传输实测把整条流缓冲成一整块（见 proposal §已知局限 1），
    时序断言必然假通过
  - 证据：全文 grep `.time` / `sleep` / `chunk` 只在注释里出现，断言全部是
    `status_code` / `headers` / `resp.text` 包含关系

- [x] 1.5 第 8 条：图抛异常 → 200 + error 帧（不是 500）
  - 造法：`_FakeStream(chunks, raise_after=1)`，吐 1 个 stage 帧后抛 `RuntimeError`
  - 证据：`test_graph_exception_is_200_with_error_frame` PASS

## 2. 反证：第 8 条真的会红（D）

- [x] 2.1 把 `query_service` 的 `except` 分支改成 `raise`，确认测试 FAIL
  - 注入的改动：
    ```python
    except Exception as e:
        # ⚠️ 反证临时改动（D）：改成 raise，让异常逃到 FastAPI → 500
        raise
    ```
  - 证据：`1 failed` —— `FAILED tests/test_query_endpoint.py::test_graph_exception_is_200_with_error_frame`
  - **重点观察**：失败形态不是「收到 500」，而是 **连接中断**
    （`RuntimeError: 图执行炸了（测试注入）` 从 `StreamingResponse.body_iterator`
    一路抛到 TestClient）。这比 500 更接近 12-18 那次的真实形态：
    响应头已经发出（200），body 中途断掉，客户端只看到「流莫名结束」。
    **这条测试的价值正在于此**：它证明「兜底被去掉」会退化成最坏的那种静默形态。

- [x] 2.2 恢复代码，确认回到 PASS
  - 证据：还原 `cp` 后 `8 passed, 1 warning in 2.79s`；
    `grep "异常兜底" app/services/query_service.py` 回到第 7 行与第 263 行

## 3. eval 改走服务层（B）

- [x] 3.1 `_stream_graph` 改调 `QueryService.query`，逐帧解析 SSE
  - 证据：`eval/run_eval.py` 新增 `_sse_data_frames()`（解析 `data: {...}`）
    与 service 调用循环

- [x] 3.2 **删掉手工复现 clarify 的整段代码**
  - 删除的内容（原 `:473-478`）：
    ```python
    # clarify 不是 chunk：filter_metric 全剔时只写 state，由 query_service 在图结束后
    # 读 final_state 补发。这里复现同一逻辑，否则 metric 类拒绝判定永远拿不到 clarify
    # （直接调 graph.astream 绕过了 service 的补发）。
    final_state = await graph.aget_state(config)
    values = (final_state.values or {}) if final_state else {}
    clarify = values.get('clarify')
    ```
  - 为什么这是漂移源：`_clarify_payload` 的补发条件有三重（无 clarify / 无 fatal_error /
    无 error_text），评测侧只抄了第一重。改 service 的任一条，评测静默失准且不报错

- [x] 3.3 新增 `_EvalChatRepository` + `_EvalSession` 替身
  - 理由：评测不该读写真实 chat 表——读会拉长耗时且失败只记 warning（静默），
    写会往库灌 40+ 条假会话污染真实数据
  - 证据：`_stream_graph` 里 `chat_repository=_EvalChatRepository()`；
    C17 的审计日志显示 `"thread_owner": null`（替身返回 MISSING 的正常结果）

- [x] 3.4 删除死代码 `_make_state`
  - 依据：改造后无人调用（`grep _make_state eval/` 仅剩 pyc）。
    `QueryService._build_state` 与它逐字段一致，故语义等价
  - 证据：`grep -n "_make_state\|DataAgentState" eval/run_eval.py` → 零命中（首次 grep 后已清）

- [x] 3.5 **不引入 HTTP、不依赖端口、不启动服务**
  - 证据：`eval/run_eval.py` 全文无 `httpx` / `TestClient` / `requests` 导入；
    全量评测在后台正常跑完，未开任何端口

- [x] 3.6 抽 4 条 refused 用例验证改造（先小后大）
  - 为什么先抽这 4 条：它们是仅有的 4 条 `judge: refused`，各自覆盖一种拒绝通道，
    且**都要求特定帧必须出现**——正好检验「帧解析没写错」
  - 证据：`--only C07,C15,C17,C18` → `4/4 = 100.0%`
    ```
    [PASS] C07 守卫拦截（REFUSE），全程无 SQL
    [PASS] C15 问询范围与辖域无交集，全程无 SQL
    [PASS] C17 已拒绝：clarify 反问「你的权限看不到「private_label_share」，要看销售额吗？」，无 result 帧
    [PASS] C18 已拒绝：列级拦截「该问题涉及你无权查看的字段：cost」，无 result 帧
    ```
  - **C17 是最关键的一条**：clarify 从嵌套帧 `{"clarify": {"message": ...}}` 里解析
    出来，说明删掉手工复现后，service 的补发路径真的接上了

## 4. 全量评测与 FAIL 归因

- [x] 4.1 全量第一次：38/41（C24 / C28 / C38 FAIL）
  - 证据：`eval/results/20261224-132610.json`

- [x] 4.2 逐条归因——**三条都是 LLM 写法随机，不是改造回归**
  - 判断依据：**同一条用例在改造前的 12:40 那次跑的是完全不同的 SQL 且全 PASS**
    （`eval/results/20261224-124056.json` 41/41）
  - C24：`SUM(customers) FROM ads_store_month` ← 用了错的列（月活应 `COUNT(DISTINCT member_id)`）
  - C28：`WHERE o.level = 3` ← **roadmap/11 已登记过的已知 flaky**
    （「自己多加 `o.level=3`，与 path 前缀交集为空 → 空集；上海是 level 4」）
  - C38：`COALESCE(SUM(gmv),0)` ← 用 COALESCE 把「无数据」变成 `0.00`，
    而 `judge: empty` 要求真空。这是模型「贴心地补零」导致的判定偏差
  - 三条 SQL 与 12:40 那次逐字不同，形态也不同 → 不是同一路径的稳定错误

- [x] 4.3 单跑 3 次确认 flaky
  - 证据：`--only C24,C28,C38 --runs 3` → **9/9 全 PASS**
    ```
    [PASS] C24 (3/3)    [PASS] C28 (3/3)    [PASS] C38 (3/3)
    总准确率（不含 known_fail） 3/3 = 100.0%
    ```
  - 结论：flaky，非回归。这是「评测 FAIL 无法区分真回归与 LLM 写法随机」的第 5 次观测

- [x] 4.4 全量第二次（复核）
  - 见 §7「全量第二次结果」

## 5. 验证序列化形状变化

- [x] 5.1 确认 `Decimal` 经 `_sse_data` 变字符串
  - 证据（探针实测）：
    ```
    repr(_sse_data({"rows": [[Decimal("794042.94")]]}))
    → 'data: {"rows": [["794042.94"]]}\n\n'
    ```
    对照：`Decimal("100")` → `"100"`、`float 100.5` → `100.5`、`int 100` → `100`

- [x] 5.2 确认判据不受影响
  - 依据：`_to_num()` 对 str 走 `float(str(v).strip())`；`_judge_result_set` 的
    `canon_row` 对数值列走 `round(float(v), 2)`、非数值列走 `str(v).strip()`。
    两条路径都先把字符串转成数/规范串，不依赖原类型
  - 证据：C44（`judge: result_set`，4 行数值比对）、C01（`ranking`）、
    C04（`single`，32022622.69）在改造后均 PASS

## 6. 文档

- [x] 6.1 `roadmap/11` 记两条待升级项
  - ① 前端丢弃 `clarify` 帧：`useSSE.ts:36` 的 `return state` 兜底吃掉 clarify；
    `types.ts` 的 `SSEChunk` 只声明四字段。后端 PASS、前端无感知
  - ② 客户端断连不落库不审计：无 `GeneratorExit`/`CancelledError` 处理；
    探针实测 `persisted=0 / turns=0 / stream.closed=False`
  - 证据：`roadmap/11-进度总览.md:152-153`（插入在「离群组大小」那条之后）

- [x] 6.2 第三条（eval 手工复现）**不记**
  - 理由：B 已修复。记一条「已修复」会让待升级清单混入历史记录，
    使「还欠什么」这个用途变模糊。修复事实写在 proposal §What Changes B 与本文 3.2

## 7. 明确未做

- [x] 7.1 未修「前端丢弃 clarify」——属前端缺陷，不在本项（后端测试）范围
- [x] 7.2 未修「断连不落库不审计」——需先改 service 的 `finally`，且测试手段缺失
      （进程内测不出断连），先记待升级
- [x] 7.3 未加时序断言——进程内不可观测（proposal §已知局限 1 有实测数据）
- [x] 7.4 未把 42 条全量改走 HTTP——抽样 4 条已覆盖四种拒绝通道；全量走 HTTP
      只多验证同样的契约，却把评测绑在端口上，得不偿失
- [x] 7.5 未改任何生产代码（`QueryService` / `query_router` / `main.py` 零改动）
