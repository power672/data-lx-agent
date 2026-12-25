# 任务：会话写入契约落地

## 一、写入条件（缺口 ①）

### `data-lx-agent/app/services/query_service.py`

- [x] 新增纯函数 `_should_persist_turn(*, sql, error, clarify, disconnected) -> bool`，判定抽出来以便单测与反证精确打洞
- [x] `_persist_turn` 改为调用它，`disconnected=True` 且无 sql/error/clarify 时 return（基线「空轮次不写」）
- [x] `rejected` 不单独判断：有 `fatal_error` 必落进 error 一支，同一个判断只留一个来源
- [x] docstring 写明「不写 chat_turn ≠ 不审计」

### `_resolve_outcome` 第 7 种枚举

- [x] 加 `disconnected=False` 参数
- [x] 判定顺序：`rejected / timeout / error / clarify / ok / disconnected / empty`
- [x] **`disconnected` 排在 `ok` / `clarify` 之后**——断开时若已有结论，那轮结局就是那个结论；排最前会把一次成功查询误标成中断
- [x] docstring 写明这个排序理由

## 二、客户端断连收尾（缺口 ②）

- [x] 加 `except (GeneratorExit, asyncio.CancelledError)` 分支，位置在 `except Exception` **之前**
- [x] 声明 `disconnected = True`；**必须 `raise`** 重抛（不 re-raise 会让 `aclose()` 报 `RuntimeError: async generator ignored GeneratorExit`）
- [x] 新增 `_cleanup_on_disconnect(...)` 普通协程（**不能留在 except 里 yield**——生成器关闭中再 yield 会抛 `RuntimeError`）
- [x] 三件事顺序固定：`stream.aclose()` → `_persist_turn`（有条件）→ `_audit_turn`（无条件）
- [x] 用 `asyncio.shield` 包住清理：不加 shield，`CancelledError` 场景下 await 会在第一个挂起点立刻再抛，收尾一行都执行不到
- [x] 清理期间再次被取消 → `pass`，由外层 `raise` 重抛原始异常
- [x] 超时边界：`if timed_out and error_text is None: error_text = TIMEOUT_MESSAGE` + `disconnected = not timed_out`

### `_audit_turn`

- [x] 加 `disconnected=False` 参数，透传给 `_resolve_outcome`
- [x] `rejected_reason` 优先级：断开 > 致命拒绝（`client_disconnect` / `values["rejected_reason"]`）

### 文档里记下实际看到的三类异常

- [x] 写进 proposal 的表格：`GeneratorExit`（aclose）与 `CancelledError`（cancel）**都不是 `Exception` 子类**，超时走 `timed_out` 置位 + break 不抛异常
- [x] 记下「不能用 `stream.closed` 判定」：实测 `graph.astream()` 返回纯 `async_generator`，无 `.closed` 属性

## 三、clarify 落库（缺口 ③）

- [x] `app/repositories/mysql/chat/models/chat_turn.py`：加 `clarify_json: Mapped[Optional[str]] = mapped_column(MEDIUMTEXT, nullable=True)`，docstring 补表结构与「历史行不回填」理由
- [x] `chat_repository.add_turn` 加 `clarify_json: Optional[str] = None` 参数，并传入 `ChatTurn(...)` 构造
- [x] `_persist_turn` 支持 `clarify` / `dropped` 参数，序列化成 `{"message": ..., "dropped": [...]}`（与 SSE 帧逐字一致）
- [x] 正常结束分支从 `clarify_frame` 取值传入，**不从 values 二次拼装**（两处拼装迟早长成两种形状）
- [x] `app/api/schemas/conversation_schema.py`：新增 `ClarifyPayload`，`TurnDTO` 加 `clarify` 字段
- [x] `app/api/routers/conversation_router.py`：`_to_turn_dto` 反序列化 `clarify_json`（只取 message / dropped 两键）
- [x] `frontend/src/types.ts`：`TurnDTO` 加 `clarify: ClarifyPayload | null`
- [x] `frontend/src/App.tsx`：`turnToMessage` 从 `turn.clarify ?? null` 还原，替换原来写死 `clarify: null` 的注释
- [x] **不回填历史 NULL 行**

### 迁移脚本

- [x] 新建 `data-lx-agent/scripts/migrate_add_clarify.py`，照 `migrate_add_owner.py` 结构：`TABLE` / `COLUMNS` / `DOWN_STEPS` / `_column_exists` / `_list_columns` / `migrate()` / `rollback()` / `main()`
- [x] `--up` / `--down` 用 `add_mutually_exclusive_group()`，同时给出时 argparse 退出码 2
- [x] `--dry-run` 只打印不执行
- [x] 幂等：列已存在（回退时已不存在）跳过并打印
- [x] 回退额外打行数前后对照，证明只动结构不动数据
- [x] 登记到 `scripts/tools.py` 的 `SUBCOMMANDS`（`migrate-clarify`）——`test_all_scripts_registered` 会强制

## 四、测试（`data-lx-agent/tests/test_session_write.py`）

- [x] ① 正常轮次（有 sql）→ 写 chat_turn，`outcome=ok`，`clarify_json` 为 NULL
- [x] ② clarify 轮次 → 写且 `clarify_json` == `{"message", "dropped"}`；先断言 clarify 帧真的推出去了
- [x] ③ 客户端断开 + 无 sql 无 error → **不写**
- [x] ④ 客户端断开 + 已产出 sql → **写**（与 ③ 成对）
- [x] ⑤ 客户端断开 → 审计必须有一行 `outcome=disconnected` / `reason=client_disconnect`；同时断言 ③ 的前提（turns 为空）
- [x] ⑤' 服务端超时 → `outcome=timeout`、`reason != client_disconnect`、**要写** chat_turn 的 error_text（与 ⑤ 成对，守「别把两种终止混成一种」）
- [x] ⑥ 反证：monkeypatch `_should_persist_turn` 恒真，重放 ③ 的断言，必须失败
- [x] ⑦ 假件签名守卫：拿真 `ChatRepository.add_turn` 的参数名卡三处假件（`eval/run_eval.py` / `test_query_endpoint.py` / `test_silent_termination.py`），缺一个就红
- [x] ⑦ 的反证：去掉 `eval/run_eval.py` 假件的 `**kwargs` → ⑦ 红并报出缺 `clarify_json`
- [x] ⑧ 落库失败 → 计数 +1，且 SSE 不受影响（帧没少、没多出 error 帧、审计 outcome 仍 ok）
- [x] ⑨ 计数为 0 时摘要不打印该行；带阳性对照（改成 3 必须打印）
- [x] ⑧ 的反证：删掉 `_count_persist_failure()` → ⑧ 红
- [x] ⑨ 的反证：把 `if persist_failures:` 改成 `if True:` → ⑨ 红并显示「会话落库 0 次失败」
- [x] `audit_spy` fixture 拦 `app.services.query_service.audit` 拿结构化 kwargs——不断言日志文本（改格式就假红）
- [x] `_run_abort_after` docstring 记下 ⑥ 当场抓到的坑：**未启动的生成器 aclose 不注入 GeneratorExit**

### T2b：让落库失败可见

- [x] `query_service` 加模块级 `_PERSIST_FAILURES = 0` + `get_persist_failures()` / `reset_persist_failures()` / `_count_persist_failure()`
- [x] `_persist_turn` 异常分支 +1，**保留原有 `logger.warning`**（多带累计次数，语义不变）
- [x] `eval/run_eval.py` 摘要：`N > 0` 时打印 `会话落库    N 次失败（写库失败不影响 SSE，但 N>0 说明这一轮的会话是空的）`
- [x] `N = 0` 不打印（沉默即正常）
- [x] 写进 JSON `out['persist_failures']`（终端会滚走，事后可回看）
- [x] **不改门禁判定**：不 FAIL、不改 exit code、不计入准确率

### 跑评测时发现并修掉的真事故

- [x] 第一轮评测日志出现 `_EvalChatRepository.add_turn() got an unexpected keyword argument 'clarify_json'`：三处假件签名没跟上 `clarify_json=`，落库抛 TypeError 被吞成 warning
- [x] 修 `eval/run_eval.py`、`tests/test_query_endpoint.py` 的 `add_turn(self, *args)` → `(self, *args, **kwargs)`
- [x] 修 `tests/test_silent_termination.py` 的 `add_turn(self, thread_id, query, sql, result, error)` → 补 `clarify_json=None`
- [x] 加 ⑦ 守卫，防同类问题重现

## 五、验收

- [x] `pytest tests/ -q` → 263 passed（253 基线 + 8 + T2b 的 2 条）
- [x] 全量评测 41/41
- [x] 八条探针 PASS
- [x] 迁移脚本 `--dry-run` 输出已贴
- [x] 迁移脚本 `--down` 输出已贴（含行数前后对照：91 → 91 未变）
- [x] 后端读回链路已验证（真库）：写入反问轮 → `get_turns` → `_to_turn_dto` → `clarify.message` / `dropped` 逐字一致；非反问轮为 None
- [x] 前端 `tsc -b` 退出 0、`npm test` 4 条 vitest 全过
- [x] 刷新场景的验证边界已确认并落字：**渲染链路未在浏览器里验证**（没起 `vite dev` + 后端联合调试）。数据链路（库 → DTO）真跑过，渲染链路（`state.clarify` → `ClarifyNotice`）只走代码路径。理由与影响写在 proposal「手工验证的边界」

## 不做

- **不在浏览器里验渲染链路**：没起 `vite dev` + 后端联合调试，所以「提示条真的画出来」这一步没有肉眼确认。数据链路（真库 → `get_turns` → `_to_turn_dto`）已验证，渲染链路本变更没改（`MessageList` 与 `useSSE` 的既有逻辑，`sse.test.ts` 已覆盖），只改了数据来源。**写「未验证」，不写「已通过」。**
- 不回填历史 NULL 行：旧轮次从未记过 clarify，state 已丢、无从还原。
- 不为「刷新场景」造一个假的验证：没在浏览器里看过就写「未验证」，不写「已通过」。
- 不改 SSE 四字段契约：`clarify` 是已登记的 L1 扩展帧，本轮不动协议。
- 不把 `disconnected` 排到 outcome 判定最前：会让出数后断开的成功查询被误标成中断。
