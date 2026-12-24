# Proposal

## 说明

本变更是 **M4 之后的第 5 项**（三期边界测试），不是 M4 的一步。
M4（多维度算子）已于 2026-12-24 五步全部落地，本项换方向：
**不再加分析能力，而是把测试推到服务层与 HTTP 层的边界上。**

之所以叫「边界」，因为此前所有测试都停在图内部：

| 已有测试 | 停在哪 |
|---|---|
| `test_silent_termination.py` | `QueryService.query` 这个 async generator 内部 |
| `test_owner_scope.py` | HTTP 层，但 `QueryService` 是替身（`_ExplodingQueryService`） |
| `eval/*.yaml` 42 条 | `graph.astream` 内部，**绕过 `QueryService`** |

三层的交界处（路由 → service → 序列化 → SSE 字节）此前没有任何测试穿过。
本项就是补这一处。

## Why

### 1. 评测绕过了服务层，且正在手工复现它的逻辑

`eval/run_eval.py` 改造前（`:449-481`）是这样跑的：

```python
async for chunk in graph.astream(input=..., context=..., config=..., stream_mode="custom"):
    if 'result' in chunk: actual = chunk['result']
# clarify 不是 chunk：... 这里复现同一逻辑
final_state = await graph.aget_state(config)
clarify = (final_state.values or {}).get('clarify')
```

代码里的注释自己承认了：

> `clarify 不是 chunk：filter_metric 全剔时只写 state，由 query_service 在图结束后`
> `读 final_state 补发。这里复现同一逻辑，否则 metric 类拒绝判定永远拿不到 clarify`
> `（直接调 graph.astream 绕过了 service 的补发）。`

**「复现同一逻辑」就是漂移的开始。** `QueryService._clarify_payload` 的补发条件有三重：

```python
if not clarify: return None
if values.get("fatal_error") is not None: return None      # 致命错误优先
if error_text is not None: return None                     # 错误已上报，不再追加反问
```

评测侧只抄了第一行。第二、三行当时不存在吗？不，它们同时存在——只是抄的时候没抄全。
只要 service 再改其中任一条，评测就静默失准，而且**不会报错**：C17（metric 类拒绝）
只会变成「未收到 clarify 帧」，看起来像模型没被拦下，实际是评测自己看错了地方。

### 2. `QueryService` 承诺「绝不让 FastAPI 抛 500」，但从未被验证

`app/services/query_service.py` 模块 docstring 第 5-6 行：

> 异常兜底：捕获一切异常（LangGraph 校验错误 / LLM 超时等），
> 统一 yield error，**绝不让 FastAPI 抛 500 导致 HTTP 连接断开**。

这是一条**对外契约**，写在注释里，没有任何测试守它。
`test_silent_termination.py` 直调生成器，观测不到状态码——
它证明了「生成器会 yield error」，但证明不了「HTTP 层是 200」，这两件事之间还隔着
`StreamingResponse` 与 FastAPI 的异常处理器。

### 3. 四种前端/传输层属性只在 HTTP 存在

`main.py:37-58` 的 CORS 与 `X-Request-ID` 中间件、`query_router.py:44` 的
`media_type="text/event-stream"`、`_sse_data` 的 `default=str` 序列化——
这四件事在图内部**一个都测不到**，但它们全都直接决定客户端收到什么。

尤其序列化：`Decimal` 经 `json.dumps(..., default=str)` 变成**字符串**
（`"794042.94"`），不是数字。这是客户端真实拿到的形状，而评测侧因为绕过
`_sse_data` 从未见过它。

## What Changes

### A. 新增 `tests/test_query_endpoint.py`（8 条）

用 `TestClient` + 自签 token（照抄 `test_owner_scope.py` 的做法，**不覆盖 `get_identity`**），
只把 `qs.graph` 换成假件——**`QueryService` 是真实例**，所以序列化、异常兜底、
clarify 补发全部真实执行。

| # | 测什么 | 断言 |
|---|---|---|
| 1 | 正常查询 | 200 + `text/event-stream` + 含 `data: {"result"` |
| 2 | 无 token | 401 + 体不含 `data:` |
| 3 | 坏 token | 401 + 体不含 `data:` |
| 4 | 越权会话 | 404 + `detail="会话不存在"` + 零 SSE 字节 |
| 5 | `X-Request-ID` | `/api/query` 响应头是合法 UUID |
| 6 | CORS 预检 | OPTIONS + Origin 白名单 → 回显 |
| 7 | clarify 能从端点出来 | 含 `data: {"clarify": {"message"` |
| 8 | **图抛异常仍是 200** | 200（非 500）+ error 帧 + 真实原因 |

第 8 条是本文件的核心：它把 docstring 的承诺变成可执行契约。

### B. `eval/run_eval.py` 的 `_stream_graph` 改走服务层

改成调 `QueryService.query(...)`，逐帧解析它产出的 SSE 文本：

```python
async for raw in service.query(question, thread_id, as_of, identity):
    payload = _sse_data_frames(raw)   # 解析 "data: {...}"
    if 'sql' in payload: sql = payload['sql']
    if 'result' in payload: actual = payload['result']
    if 'error' in payload: error = payload['error']
    if 'clarify' in payload: clarify = (payload['clarify']).get('message')
```

**删掉手工复现 clarify 的整段代码**——它正是漂移源。

约束：
- **不引入 HTTP、不依赖端口、不启动服务**。进程内调 service，保持评测「可离线跑」。
- 新增 `_EvalChatRepository` 替身：评测不该读写真实 chat 表（读会拉长耗时且失败静默，
  写会污染 40+ 条假会话）。图的 checkpointer（`MemorySaver`）不受影响，
  所以 `QueryService` 内部的 `graph.aget_state(config)` 拿到的仍是本次真实图状态。
- 删除已成为死代码的 `_make_state`（原仅被 `graph.astream(input=...)` 使用）。

**一个必须记住的行为变化**：`actual` 里的 `Decimal` 现在是字符串。
判据函数本来就都走 `_to_num` / `str()` 归一化，数值比对不受影响——
但这是行为变化，不能假装没发生（见 `tasks.md` 5.2 的验证）。

### C. `roadmap/11` 记两条待升级项

① 前端丢弃 `clarify` 帧（`useSSE.ts:36`）——「静默终止」在客户端侧的同构缺陷
② 客户端断连不落库不审计（`query_service.py` 无 `GeneratorExit`/`CancelledError` 处理）

原计划的第三条「eval 手工复现 service 逻辑」**不记**：B 已经把它修掉了，
记一条「已修复」只会让待升级项清单混入历史记录。修复事实写在本文与 `tasks.md` 里。

## 已知局限

### 1. 进程内 ASGI 传输测不了时序

这是本次摸底最重要的发现，且**推翻了一个流行假设**。

改造前我以为「`TestClient` 会缓冲、`ASGITransport` 能逐块读」。实测
（`fastapi 0.128.0` / `starlette 0.50.0` / `httpx 0.29.0`，服务端异步生成器
yield 6 帧、每帧间隔 `await asyncio.sleep(0.08)`）：

| 方式 | 首个 chunk 到达时间 | chunk 数 |
|---|---|---|
| `TestClient().post(...)` | 0.573s | **1**（6 帧合并） |
| `TestClient().stream(...).iter_raw()` | 0.581s | **1** |
| `httpx.AsyncClient(ASGITransport).stream().aiter_raw()` | 0.573s | **1** |

三者都是**一次性缓冲完再交出**。因此：

- 帧的顺序 / 心跳间隔 / 单步超时是否 kill 了任务 —— **进程内不可观测**
- 「静默终止」这个历史 bug 的回归测试**必须留在 `service.query` 层**
  （现在就在 `test_silent_termination.py`，位置是对的，不要搬）
- 本文件的 8 条**不含任何依赖 chunk 时序的断言**——那类断言在进程内必然假通过

### 2. 「客户端断连」既无处理也无测试手段

实测（探针，`await gen.aclose()` 模拟断开）：

```
persisted=0   turns=0   stream.closed=False
```

落库/审计只写在 `else:`（正常结束）与 `except:`（异常）分支，断开走 `finally:`，
两个分支都不进。且底层 `graph.astream` 的生成器没被 `aclose()`。

而进程内传输**测不出**断连（break 掉 `aiter_raw()` 后服务端 `finished=True`，
流早跑完了），必须起真端口 + 真网络。故此项只记待升级，本项不修。

### 3. 8 条测试的定位是「一次性基础设施」

它们验证的是「链路通不通」，与用例内容无关。第 1 条和第 40 条查询验证的是
同一件事。所以这 8 条不该随用例演进反复扩写——契约稳定后它们基本不动。

## What Does Not Change

- 42 条评测用例的判定逻辑（`_judge` / `_judge_result_set` / `_judge_refused` 一行未改）
- `QueryService` 与 `query_router` 的生产代码（本次零改动）
- `test_silent_termination.py` 的位置与做法（时序测试留在 service 层是对的）
- 评测不依赖端口、不启动服务这一性质（B 是进程内调 service，不是 HTTP）
- 会话归属、鉴权、CORS 的生产行为（只测不改）

## Risks

1. **序列化形状变化可能影响判据**（中）——`Decimal` → 字符串。判据函数已按
   `_to_num`/`str()` 归一化，且全量评测验证。若某条用例曾依赖 `Decimal` 类型，
   会以 FAIL 形式暴露，不会静默通过。
2. **`_EvalChatRepository` 掩住了真实落库路径**（低）——评测本就不该落库，
   替身是有意的；但若将来有人想通过评测验证落库，会发现测不到，需另建测试。
3. **单跑 3/3 PASS 不能证明「改造无影响」**（中）——LLM 写法随机，3 次不足以排除
   偶发。真正的证据是「同一批用例改造前后 SQL 生成路径等价」：本次沿用同一
   `graph` + 同一 `_make_state` 字段（`QueryService._build_state` 与它逐字段一致），
   且全量跑两次都无系统性 FAIL。
4. **CORS 测试依赖 `main.py` 的白名单默认值**（低）——若生产用 `APP_CORS_ORIGINS`
   覆盖，测试断言的 `localhost:5173` 默认值仍成立（测试环境不设该变量）；
   但若有人把它改成别的默认值，测试会红——这是期望行为（默认值本身就是契约）。
