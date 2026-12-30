# 任务清单

## 一、新建测试文件（`tests/test_chat_storage_location.py`）

- [x] 按路径加载 / import 真实模块（`ChatBase`、三个 manager、`dependencies`、`QueryService`）
- [x] `_SpySessionFactory` / `_FakeSessionCtx` / `_ExplodingRepository` 三个替身
- [x] `_fetch_rows(cfg, sql)`：只读 SQL，连不上库 `pytest.skip`

## 二、① ORM 层

- [x] `test_orm_chat_tables_only_on_chat_base`
- [x] 先 import meta 模型触发 `Base.metadata` 注册（否则断言空转永远绿）

## 三、② 配置层

- [x] `test_chat_manager_bound_to_distinct_chat_database`
- [x] 三库 database 两两不同 + 三个 `db_config` 不共享对象

## 四、③ 接线层

- [x] `test_chat_wiring_only_touches_chat_manager`
- [x] monkeypatch 三个 manager 的 `session_factory` 为 spy
- [x] `get_chat_session()` 只触发 chat manager
- [x] `get_chat_repository` 的依赖声明是 `get_chat_session`
- [x] `QueryService._load_chat_history` / `_persist_turn` 不碰 meta/dw 仓储（exploding）

## 五、④ 真库层

- [x] `test_information_schema_conversation_lives_only_in_chat_db`
- [x] 会话表 2 行全在 chat；chat BASE TABLE == 2；meta/dw 会话列 == 0
- [x] 连不上 MySQL 时 `pytest.skip`

## 六、四条反证（逐个注入 + 恢复）

- [x] 反证 ①：`conversation.py` 改继承 meta `Base` → 1 failed（`ChatBase.metadata` 只剩 `chat_turn`）
- [x] 反证 ②：`app/clients/__init__.py` chat manager 绑 `db_meta` → 1 failed（`'meta' == 'chat'`）
- [x] 反证 ③：`get_chat_repository` 依赖改 `Depends(get_meta_session)` → 1 failed（`get_meta_session is get_chat_session`）
- [x] 反证 ④：monkeypatch `_fetch_rows` 返回伪造的 `("meta","chat_turn")` 行 → 1 failed（`{'chat','meta'} == {'chat'}`）
- [x] 全部恢复，`git status --short` 里无业务文件改动

## 七、mapping 改 MAPPED

- [x] `spec_verifiers.yaml` 新增 `conversation-storage#存储位置`
- [x] `check: pytest_collects` + `path` + 4 个 `node_ids`
- [x] `note` 正面回答旧反对意见 + **边界声明**（不证明运行期绝无跨库写）
- [x] 改写 `:305-311`「刻意不补」注释
- [x] `node_ids` 缺陷注入验证：改名一条 → BROKEN

## 八、文档同步

- [x] `roadmap/11:135` 三态副本（50/24/4/78）
- [x] `roadmap/11:137-146` 引用块副本（50/24/4）
- [x] `roadmap/11:183` B 档 5 → 4
- [x] `TEMP-work-plan.md:100` 的 5 条列表（去掉 `#存储位置`，标已补）
- [x] `AGENTS.md` 单测条数 396 → 400（探针 [6/8] 报的实数）

## 九、验收

- [x] `pytest tests/test_chat_storage_location.py -q`：4 passed
- [x] `pytest -q`：396 → **400 passed**
- [x] `check_evidence --specs`：**50 / 24 / 4 / 78**，BROKEN 0，PASS
- [x] 八条探针 PASS
- [x] `openspec validate chat-storage-location-tests --strict`：valid
