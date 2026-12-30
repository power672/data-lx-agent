# `conversation-storage#存储位置` 四层验证：UNMAPPED → MAPPED

## Why

`conversation-storage#存储位置`（基线 `openspec/specs/conversation-storage/spec.md:11-19`）
是 2026-12-24 三态化以来**刻意留着**的 5 条 UNMAPPED 之一。

Requirement 原文：

> 存储位置 SHALL 使用独立 MySQL 库 `chat`，与 `meta`、`dw` 物理隔离，且只含两张表。
> - 独立 MySQL 库 `chat`，与 `meta`（元数据）、`dw`（数仓只读）物理隔离
> - 两张表：`conversation`、`chat_turn`
>
> #### Scenario: 读写只落 chat 库
> - **WHEN** 会话被读取或写入
> - **THEN** 只访问 `chat` 库，不向 `meta` 或 `dw` 写入任何会话数据

只有 1 个 Scenario。

**为什么当时不登记映射**：`openspec/spec_verifiers.yaml:305-311` 写着——

> 「存储位置：可以写 `SELECT COUNT(*) FROM information_schema.tables ...` 得 2，
> 但那证明的是『表在』，而需求要的是『读写只落 chat 库、不往 meta/dw 写』。
> 用一个『表存在』的判据冒充『不跨库写』，是本次要消灭的那种假映射。」

这条反对意见是对的，而且**必须被正面回答**，不能换个包装再登记一次同样的判据。

**本次的回答是四层判据**（不是只查表在）：ORM 层（表只挂 chat 自己的
`ChatBase`，不在 meta 的 `Base` 上）、配置层（chat manager 绑 `chat` 库、
三库 database 互不相同）、接线层（会话入口只碰 chat manager；`QueryService`
读历史/落库只走 `self.chat_repository`）、真库层（`information_schema` 的
负向断言：会话表只在 chat、chat 库 BASE TABLE 正好 2 张、meta/dw 无会话列）。

同时**诚实写清边界**：这四层证明的是「结构上只能走 chat + 真库里 meta/dw
无会话表/列」，**不证明运行期绝无对 meta/dw 的会话写**（那要 manager 级
audit spy，本次未做）。这条边界进 `spec_verifiers.yaml` 的 `note`，不藏起来。

## What Changes

新建 `data-lx-agent/tests/test_chat_storage_location.py`，**4 条**测试，
每层一条，**每条附反证**（逐个注入缺陷验证测试真的会红）：

### ① ORM 层（不连库）—— `test_orm_chat_tables_only_on_chat_base`

- `ChatBase.metadata.tables == {"conversation", "chat_turn"}`
- 两张表的 `__table__.metadata` 就是 `ChatBase.metadata`
- import meta 模型后，`Base.metadata` 里**不含**这两张表
  （⚠️ 必须先 import meta 模型：`Base.metadata` 是懒注册的，不 import 时
  它是空的，断言会空转成永远绿）
- 反证：`conversation.py` 改继承 `app.models.base.Base` → ① 红
  （`ChatBase.metadata` 只剩 `chat_turn`）

### ② 配置层（不连库）—— `test_chat_manager_bound_to_distinct_chat_database`

- `chat_mysql_client_manager.db_config.database == "chat"`
- chat / meta / dw 三个 database 两两不同
- 三个 manager 不共享同一个 `db_config` 对象
- 反证：`app/clients/__init__.py` 把 chat manager 改成 `app_config.db_meta` → ② 红

### ③ 接线层（不连库，**正面回答旧反对意见的关键**）—— `test_chat_wiring_only_touches_chat_manager`

- monkeypatch 三个 manager 的 `session_factory` 为记录调用的 spy
- 调 `get_chat_session()` → 只触发 chat manager，meta/dw 的工厂零调用
- `get_chat_repository` 的 session 依赖**声明为** `get_chat_session`
- `QueryService._load_chat_history` / `_persist_turn` 的 `meta_mysql_repository`
  与 `dw_mysql_repository` 传 `_ExplodingRepository`（一碰就抛）——
  两者都只调 `self.chat_repository`
- 反证：`dependencies.py` 的 `get_chat_repository` 依赖改成 `Depends(get_meta_session)` → ③ 红

### ④ 真库层（skip 兜底）—— `test_information_schema_conversation_lives_only_in_chat_db`

- `information_schema.tables`：`table_schema IN ('chat','meta','dw') AND
  table_name IN ('conversation','chat_turn')` → 2 行、全在 chat
- chat 库 `table_type='BASE TABLE'` 数 == 2
- `information_schema.columns`：meta/dw 中 `column_name IN ('thread_id','turn_no')` 计数 == 0
- 连不上 MySQL 时 `pytest.skip`（抄 `tests/test_disabled_metrics.py:63` 的写法）
- 反证：monkeypatch `_fetch_rows` 返回伪造的 `("meta","chat_turn")` 行 → ④ 红

（⑤「grep chat_repository 源码不引用 meta/dw manager」可选，本次未加：
接线层已经用 exploding repository 测了运行时行为，源码 grep 是更弱且
易被注释误伤的同义判据。）

### 二、映射登记 + 旧注释改写

`openspec/spec_verifiers.yaml`：

- `:305-311` 那段「刻意不补」注释改写成「已由 `chat-storage-location-tests`
  改为四层判据（ORM / 配置 / 接线 / 真库负向），非『表在』单条」
- 新增 `conversation-storage#存储位置`：`pytest_collects` +
  `node_ids`（4 个函数名逐条点名）+ `note`（正面回答 + 边界声明）

## What Does Not Change

- 不改 `conversation-storage` 基线（无 delta，`skip_specs: true`）
- 不改任何业务代码（`git diff` 业务目录为空）
- 不动 `conversation-storage#前端契约`（仍 UNMAPPED，它要前端测试框架）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `pytest tests/test_chat_storage_location.py -q` | 4 passed |
| 2 | 四条反证逐个注入 | 各自 1 failed（断言，不是语法错） |
| 3 | `check_evidence --specs` | **50 / 24 / 4 / 78**，BROKEN 0，PASS |
| 4 | `pytest -q` 全量 | 396 → **400 passed** |
| 5 | 八条探针 | PASS（`[6/8]` 若因单测数报 FAIL，按报的实改 AGENTS.md） |
| 6 | `openspec validate` | valid |
