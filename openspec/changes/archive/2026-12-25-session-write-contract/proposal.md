# 会话写入契约落地（session-write-contract）

## Why

基线 `openspec/specs/conversation-storage/spec.md` 的两节契约，实现只对了一半：

### 基线原文（照抄）

**写入契约**（`spec.md:67-84`）：

```
### Requirement: 写入契约
写入契约 SHALL 在流结束后写入，写库失败只记日志，不影响已进行的 SSE。

- 流结束后写入；写库失败只记日志，不影响 SSE
- 客户端断开且既无 sql 也无 error 时不写
- 首轮自动建 conversation，`title` = 问题前 20 字

#### Scenario: 写库失败不影响 SSE
- **WHEN** 流结束后写库失败
- **THEN** 只记日志，SSE 已推送内容不受影响

#### Scenario: 空轮次不写
- **WHEN** 客户端断开且本轮既无 sql 也无 error
- **THEN** 不落库，不产生空轮次记录

#### Scenario: 首轮自动建会话
- **WHEN** 某 `thread_id` 的首轮结束
- **THEN** 自动创建 `conversation`，`title` 取问题前 20 字
```

**读取契约**（`spec.md:57-65`）：

```
### Requirement: 读取契约
读取契约 SHALL 以 MySQL 为 `chat_history` 唯一来源，取最近 5 轮。

- `chat_history` = 最近 5 轮（query + sql），唯一来源是 MySQL
- MemorySaver 仅作图运行时状态，不得再作为历史来源

#### Scenario: 历史只来自 MySQL
- **WHEN** 需要注入多轮历史
- **THEN** 从 MySQL 取最近 5 轮（query + sql），不从 MemorySaver 取历史
```

### 三处缺口，都在同一个函数 `_persist_turn` 上

**① 写入契约未实现。** 契约要求「客户端断开且既无 sql 也无 error 时不写」，实现是**无条件写**。跑一半就断开的轮次会在 `chat_turn` 里留下一条 `query` + 三个 NULL 的空记录。契约里那条 `Scenario: 空轮次不写` 从来没有被任何代码或测试守住。

**② 客户端断连不落库也不审计。** `GeneratorExit` 继承 `BaseException`，而现有代码只有 `except Exception` 和 `else`。断开时两条分支都不进，直接落到 `finally`——既不写 `chat_turn`，也不写 `[AUDIT]`。事后连「有人访问过这个会话」都查不到。

**③ clarify 帧不落库。** `chat_turn` 只有 `query / sql_text / result_json / error_text` 四列。反问那一轮没有 sql、没有 result、没有 error，除 `query` 外全是 NULL。刷新后前端只剩一个进度条，用户在页面上看不到「系统刚才问了他什么」，也就无从理解自己那条回答是在回哪个问题。

**为什么这三处必须一起修**：它们共用一个函数、共用一次落库。① 决定「写不写」，② 决定「断开那一刻走哪条分支」，③ 决定「写了哪些列」。只修 ① 会出现「断开的轮次不写了，但审计也没有」；只修 ② 会出现「审计有了，空轮次照样写」；只修 ③ 会出现「反问存下来了，但那一轮本来就不该写」——三条互相咬合。

## What Changes

### 一、写入条件（缺口 ①）

`_persist_turn` 从「无条件写」改为有条件，判定抽成纯函数 `_should_persist_turn`：

```python
def _should_persist_turn(*, sql, error, clarify, disconnected: bool) -> bool:
    has_outcome = bool(sql) or bool(error) or bool(clarify)
    if disconnected and not has_outcome:
        return False
    return True
```

该写：产出 sql / 产出 error 帧 / 产出 clarify。不写：客户端断开且以上都不成立。

`outcome == rejected` 不单独判断——它有 `fatal_error`，必然落进 error 一支。同一个判断只留一个来源。

**抽成纯函数的理由**（不是"为了好看"）：它是本变更唯一一条行为条件，必须能被单独观测。埋在 async 生成器里只能靠跑完整个图来验证，而跑完整个图恰恰拿不到「断开」这个场景。同时反证 ⑥ 要能精确地把这一条去掉让测试变红——函数在手，去掉判断就是改一行 `return True`；逻辑内联时"去掉条件"意味着删掉一个 if 块，容易连别的行为一起改掉，红是红了，但红的原因说不清。

### ⚠️ 不写 `chat_turn` ≠ 不审计

这是本变更最容易做错的地方。断开的轮次**必须**写 `[AUDIT]`：`outcome="disconnected"`、`rejected_reason="client_disconnect"`。

会话表不写是因为「没有内容可记」，审计不能少是因为「发生了一次访问」。这是契约两侧的要求，不能只做一半。

### ⚠️ 区分「客户端断开」与「服务端取消 / 超时」

两类终止的处置完全不同：`timeout` 是服务端到点，**有 error 帧**、要写 `chat_turn` 的 `error_text`；`client_disconnect` 是客户端走了，服务端没机会说话。混成一种，「服务端慢」与「用户不耐烦」就再也分不开，而这恰恰是判断该优化查询还是该调超时的唯一依据。

**实际看到的三类异常与判定方式**（都是本变更中实测到的，不是推测）：

| 异常 | 触发方式 | 是否 `Exception` 子类 | 判定 |
| --- | --- | --- | --- |
| `GeneratorExit` | `gen.aclose()`（客户端断开，ASGI 取消响应） | **否**（`BaseException` 的子类） | `client_disconnect` |
| `asyncio.CancelledError` | `task.cancel()`（外层取消） | **否**（`BaseException` 的子类） | `client_disconnect` |
| 无异常（`timed_out` 置位 + `break`） | 超过 `_TOTAL_TIMEOUT`（180s） | — | `timeout` |

关键事实：**前两类都不是 `Exception` 的子类**，所以 `except Exception` 一条都抓不到——这就是缺口 ② 的技术根因。

**不能用 `stream.closed` 判定断开**：实测 `graph.astream()` 返回的是纯 `builtins.async_generator`，`hasattr(stream, 'closed')` 为 `False`。归档 `2026-12-24-endpoint-test/proposal.md:157` 记的 `stream.closed=False` 不能直接照用。替代信号是 `ag_frame is None`（aclose / 耗尽后为 `True`）。

**唯一的边界重叠**：超时已置位，但客户端恰好在「yield 超时 error 帧」那一刻断开。此时 `error_text` 还没赋上值，而这一轮的事实是「服务端到点了」而不是「客户端提前走了」。按 `timeout` 记账并补上 `error_text`，否则 `chat_turn` 会缺这一轮的错误原因、审计也会把一次超时误标成中断：

```python
if timed_out and error_text is None:
    error_text = TIMEOUT_MESSAGE
disconnected = not timed_out
```

### 实现要点（三条实测踩出来的）

**1. `GeneratorExit` 处理里必须 re-raise。** 否则 `aclose()` 报 `RuntimeError: async generator ignored GeneratorExit`。

**2. `GeneratorExit` 之后再 yield 会抛 `RuntimeError`。** 所以断开清理逻辑不能留在 except 分支里 yield，必须抽成普通协程 `_cleanup_on_disconnect`。

**3. `CancelledError` 场景下必须用 `asyncio.shield`。** 不加 shield 的 await 会在第一个挂起点立刻再抛 `CancelledError`，收尾一行都执行不到。

`_cleanup_on_disconnect` 三件事的顺序不能换：**先 `stream.aclose()` → 再落库（有条件）→ 最后审计（无条件）**。

### `disconnected` 在 outcome 枚举里的位置

`_resolve_outcome` 从 6 种枚举变 7 种（判定顺序即优先级）：

```
rejected / timeout / error / clarify / ok / disconnected / empty
```

**`disconnected` 排在 `ok` / `clarify` 之后**，不是排最前。理由：断开时如果已经有结论，那一轮的结局就是那个结论。用户在出数之后关掉页面，这一轮仍然「答完了」，记成 `disconnected` 会把一次成功查询误标成中断。

### 二、clarify 落库（缺口 ③）

- 迁移脚本 `scripts/migrate_add_clarify.py`：`chat_turn` 加 `clarify_json` `MEDIUMTEXT NULL`，含 `--dry-run` / `--down` / 幂等。照 `migrate_add_owner.py` 的结构写。
- `_persist_turn` 传参写 `{"message": ..., "dropped": [...]}`，与 SSE clarify 帧的载荷**逐字一致**——两处不能有两种形状，否则刷新前后渲染不同。
- `chat_turn.py` 加 ORM 列；`chat_repository.add_turn` 加 `clarify_json` 参数（只存字符串，不在仓储层再拼一次）。
- `TurnDTO` / `_to_turn_dto`（后端）+ `TurnDTO` / `turnToMessage`（前端）补该字段，读回时还原 `clarify: {...}`。
- **不回填历史 NULL 行**：旧轮次从来没有记过 clarify，state 已丢、无从还原；给它们写 `null` 与留 NULL 是同一件事，回填只会制造「曾经记过」的错觉。

### 三、测试（`tests/test_session_write.py`）

5 条主断言 + 1 条反证 + 1 条超时对照（与 ⑤ 成对，守「别把两种终止混成一种」）+ 1 条假件签名守卫：

| # | 场景 | 断言 |
| --- | --- | --- |
| ① | 正常轮次（有 sql） | 写 chat_turn，`outcome=ok`，`clarify_json` 为 NULL |
| ② | clarify 轮次 | 写，且 `clarify_json` == `{"message", "dropped"}` 逐字一致 |
| ③ | 客户端断开 + 无 sql 无 error | **不写** |
| ④ | 客户端断开 + 已产出 sql | **写**（这一轮是有效的） |
| ⑤ | 客户端断开 | 审计**必须**有一行 `outcome=disconnected` / `reason=client_disconnect` |
| ⑤' | 服务端超时 | `outcome=timeout`，且**要写** chat_turn 的 `error_text` |
| ⑥ | 反证：把「不写」条件去掉 | ③ 必须红 |
| ⑦ | 假件签名的 `add_turn` 能否吃下 `clarify_json=` | 三处假件一个都不能漏 |

**③ 与 ④ 必须成对**：只测「不写」无法证明「该写的时候还在写」——把 `_should_persist_turn` 写死成 `return False` 也能让 ③ 通过，那等于「断了就不记」，用户投诉查询没记录时会无从查证。

**⑥ 的做法**：不是让人手改源码再跑一遍（那样"红没红"没人记得），而是在测试里 monkeypatch 掉条件函数，把 ③ 的断言逻辑原样重放一遍，断言它此时必须失败。这条反证守的是「③ 测的是不是条件本身」——如果哪天有人把条件删了、③ 却还绿着，说明 ③ 测的是别的东西。

**⑥ 在本次实现中当场抓到一个真问题**：本文件第一版用 `gen.aclose()` 去模拟断开，但**生成器停在「未启动」状态时 aclose 不会在挂起点注入 `GeneratorExit`**，查询体一行都不执行——既不落库也不审计，看上去正好符合「断开不写」，实际是通过了一个没跑过的测试。被 ⑥ 抓住后改成「先取满 1 帧让生成器停在 yield 上，再 aclose」。这个教训写进了 `_run_abort_after` 的 docstring。

### ⑦ 是跑评测时真出的事故换来的

第一轮全量评测（`eval/results/20261225-174521.json`）日志里出现了这一行：

```
WARNING | app.services.query_service:_persist_turn:694 - 会话落库失败（不影响响应）：
         _EvalChatRepository.add_turn() got an unexpected keyword argument 'clarify_json'
```

`add_turn` 加了 `clarify_json=` 关键字之后，三处假件的签名（`eval/run_eval.py`、`tests/test_query_endpoint.py`、`tests/test_silent_termination.py`）没跟上，落库抛 `TypeError`，被 `_persist_turn` 的 `except Exception` 吞成一行 warning。**于是评测 40/41、单测全绿，而"落库"这件事一次都没成功。**

这不是新病，是本变更在治的那个病的又一个马甲：代码在写库，写库路径却是死的，所有门禁都绿。所以修完三处假件之后加了 ⑦——它不测行为，测**签名**：拿真 `ChatRepository.add_turn` 的参数名去卡三处假件，缺一个就红。反证做过：把 `eval/run_eval.py` 的 `**kwargs` 去掉，⑦ 立刻红并指名道姓报出 `_EvalChatRepository.add_turn 缺参数 ['clarify_json', ...]`。

**教训**：给真仓储加参数时，假件是外部依赖，测试和评测都不会因为假件"少收一个 kwarg"而失败——异常被契约要求的"写库失败只记日志"吞掉了。那个契约本身是对的（不影响 SSE），但它把"假件没跟上"这件事也一并吞了。

### T2b：让落库失败可见（⑦ 只防一类，剩下几类仍静默）

⑦ 守的是「签名漂移」。但落库失败还有别的成因——DB 不可用、表结构漂移、列名改动——它们都不会被 ⑦ 抓到，且失败后同样只留一行 WARNING。

**动作（不改判定）**：`query_service` 加模块级计数。

```python
_PERSIST_FAILURES = 0   # 模块级，仅供本轮进程内汇总

def get_persist_failures() -> int: ...
def reset_persist_failures() -> None: ...
def _count_persist_failure() -> int: ...
```

`_persist_turn` 异常分支里 `+1`，**保留原有 `logger.warning`**（原语义不变，只是多带上累计次数）。`eval/run_eval.py` 的摘要读该计数，`N > 0` 时打印：

```
会话落库    4 次失败（写库失败不影响 SSE，但 N>0 说明这一轮的会话是空的）
```

**为什么不改判定**：契约说「写库失败不影响 SSE」，那就不该因为落库失败让评测红。闸门判的是「答得对不对」，落库失败判的是「这一轮有没有留痕」——两件事，混在一起会让一次 DB 抖动把所有正确答案打成 FAIL。只让它在摘要里**必须被看见**。

**为什么 N=0 不打印**：0 次失败是常态。每次都印一行「0 次失败」，等于训练读者忽略这一行；真出问题时同样会被忽略。**沉默即正常**。

**为什么是模块级 int 而不是实例属性**：`QueryService` 每请求新建实例（`dependencies.py` 的 yield 依赖），实例属性随请求消失，汇总无从谈起。进程级计数正好对应「一个进程跑一轮评测 / 一次服务」这个口径。并发下 `+= 1` 非原子，可能丢计数——接受：这个数用于「是否有问题」（0 vs 非 0），不用于精确计费。

**也写进 JSON**（`out['persist_failures']`）：终端摘要会滚走，而「这次评测的会话是不是全空」是值得回看的事实。

两条测试（⑧ ⑨）：
- ⑧ 落库失败 → 计数 +1，且 **SSE 不受影响**（帧没少、没多出 error 帧、审计 outcome 仍 ok）。三件事必须一起断言，缺一条就守不住契约。
- ⑨ 计数为 0 时摘要**不**打印该行，并带阳性对照（改成 3 必须打印）——否则「不打印」可以靠「永远不打印」通过。

两条反证都做过：删掉计数 → ⑧ 红；把 `if persist_failures:` 改成 `if True:` → ⑨ 红并显示 `会话落库    0 次失败`。

## 手工验证的边界（做了什么、没做什么）

**已做：后端读回链路，真库真数据。**

用临时脚本（跑完即删）走真实 MySQL：建一个临时会话 → 用 `_persist_turn` 的同一形状写入反问轮次 → `repo.get_turns()` 读回 → 过 `_to_turn_dto` → 断言 DTO 还原。实测输出：

```
[库内 clarify_json] {"message": "你的权限看不到「private_label_share」，要看销售额吗？", "dropped": ["private_label_share"]}
[DTO.clarify]      message='你的权限看不到「private_label_share」，要看销售额吗？' dropped=['private_label_share']
[PASS] 刷新后提示条可还原：message 与 dropped 都与写入时逐字一致
[历史行 clarify]   None
[PASS] 非反问轮 clarify 为 None（历史 NULL 行不回填）
[cleanup] 已删除临时会话 verify-refresh-370ca45e
```

即「反问轮次到了前端手里，`clarify` 有值；旧行到了前端手里，`clarify` 是 None」这一段链路是**真跑过的**，不是推的。临时会话已删除，库里没留痕迹。

**前端侧：** `tsc -b` 通过（exit 0）、`npm test` 4 条 vitest 全过。`turnToMessage` 的改动是 `clarify: null` → `turn.clarify ?? null`，类型由 `TurnDTO.clarify: ClarifyPayload | null` 守住。

**未做：在浏览器里点一遍「反问 → 刷新 → 看提示条」。** 没有起 `vite dev` + 后端联合调试，所以「`MessageList` 的 `state.clarify && <ClarifyNotice>` 真的渲染出了提示条」这一步**只在代码路径上成立，没有肉眼确认**。这一段依赖 `useSSE` 的既有渲染逻辑（该逻辑本就有 `sse.test.ts` 覆盖），本变更没有改它，只改了数据来源。

结论：数据链路已验证，渲染链路未肉眼验证。

## Impact

- `data-lx-agent/app/services/query_service.py`：`_should_persist_turn` 新增（纯函数）；`_resolve_outcome` 加 `disconnected` 参数与第 7 种枚举；`_persist_turn` 改为有条件写入 + 支持 `clarify` / `dropped` / `disconnected`；新增 `except (GeneratorExit, asyncio.CancelledError)` 分支；新增 `_cleanup_on_disconnect`；`_audit_turn` 加 `disconnected` 参数并改 `rejected_reason` 优先级。
- `data-lx-agent/app/repositories/mysql/chat/models/chat_turn.py`：加 `clarify_json` 列。
- `data-lx-agent/app/repositories/mysql/chat/chat_repository.py`：`add_turn` 加 `clarify_json` 参数并传入构造。
- `data-lx-agent/app/api/schemas/conversation_schema.py`：新增 `ClarifyPayload`，`TurnDTO` 加 `clarify`。
- `data-lx-agent/app/api/routers/conversation_router.py`：`_to_turn_dto` 反序列化 `clarify_json`。
- `data-lx-agent/scripts/migrate_add_clarify.py`：新增迁移脚本。
- `data-lx-agent/scripts/tools.py`：登记 `migrate-clarify` 子命令（`test_all_scripts_registered` 强制）。
- `data-lx-agent/frontend/src/types.ts`、`frontend/src/App.tsx`：`TurnDTO.clarify` + `turnToMessage` 还原。
- `data-lx-agent/tests/test_session_write.py`：新增 10 条（8 条会话写入契约 + T2b 的 ⑧⑨）。
- 归档影响：`skip_specs: true`，无 spec delta。
