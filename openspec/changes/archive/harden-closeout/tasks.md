# Tasks: 收口加固（T1–T4）

> 状态标记：[x] 已完成 · [ ] 待办
> 执行纪律：每个任务独立完成 + 独立验收；允许分批 apply（T1 → 验收 → T2 → …）。
> 本变更暂不使用 git，回滚手段见 design.md「回滚策略」。

## 依赖关系

```
T1（密钥外置）──┐
T2（dw 只读账号）──┤  相互独立，建议按序做
T3（基线纠偏）────┤
T4（交接 + 归档）──┘  T3/T4 可并行
```

---

## T1 · 密钥外置

**目标**：目录内无真实 key；缺 key 时报错可读。

**改动**
1. `data-lx-agent/conf/app_config.yaml` 第 42 行：
   `api_key: sk-e42d****（已吊销）`
   →
   `api_key: ${oc.env:DEEPSEEK_API_KEY,""}`
2. `data-lx-agent/app/agent/llm.py` 的 `get_llm()` 开头加校验：

```python
if not app_config.llm.api_key:
    raise RuntimeError(
        "未设置 DEEPSEEK_API_KEY 环境变量，无法初始化 LLM。\n"
        'PowerShell: $env:DEEPSEEK_API_KEY="sk-..."\n'
        "或使用 .env：uv run --env-file .env python ..."
    )
```

3. 新增 `data-lx-agent/.env.example`：

```text
# 复制为 .env 后填入真实值；.env 已被 .gitignore 忽略
DEEPSEEK_API_KEY=sk-your-key-here
```

4. `data-lx-agent/.gitignore` 追加 `.env.local`
5. `data-lx-agent/README.md` 增加「启动前准备」小节（两种设置方式）
6. **人工**：到 platform.deepseek.com 吊销 `sk-e42d****（已吊销）`，生成新 key
7. 在 `harden-closeout/progress.md` 记录 T1（含改前值）

**验收**
- [x] `Get-ChildItem -Recurse -File | Where-Object { $_.FullName -notmatch '\\(\.venv|node_modules|npm-cache|npm-global|models)\\' } | Select-String -Pattern 'sk-[A-Za-z0-9]{20,}'` 无输出
- [x] 未设环境变量执行 `uv run python -c "from app.agent.llm import get_llm; get_llm()"` → 抛中文 RuntimeError
- [x] 用真实 key 发起一次模型调用（invoke）并返回内容，不是仅 init 成功
- [x] 知识库构建脚本（不需 LLM）仍可正常导入运行

**回滚**：用 `.bak` 还原 `app_config.yaml` 与 `llm.py`

---

## T2 · dw 只读账号（落实约束 A3）

**目标**：数据库层拒绝写操作，应用层白名单保留。

**改动**
1. 新增 `data-lx-agent/mysql/init/02-dw-reader.sql`：

```sql
-- 约束 A3：dw 库只读账号（纵深防御第二层）
CREATE USER IF NOT EXISTS 'dw_reader'@'%'
  IDENTIFIED WITH mysql_native_password BY '123456';
GRANT SELECT ON dw.* TO 'dw_reader'@'%';
FLUSH PRIVILEGES;
```

2. 现有容器手动执行一次（init 脚本只在空数据目录跑）：

```powershell
docker exec -i data-lx-mysql mysql -uroot -p123456 < mysql/init/02-dw-reader.sql
```

3. `conf/app_config.yaml` 的 `db_dw.user` 改为 `dw_reader`（password 不变）
4. `db_meta` 保持 root（构建脚本需 truncate / insert）
5. progress.md 记录 T2

**验收**
- [x] 只读查询：`docker exec -i data-lx-mysql mysql -udw_reader -p123456 dw -e "SELECT COUNT(*) FROM dim_region;"`
- [x] 写操作被拒：`... -e "INSERT INTO dim_region(region_id, region_name) VALUES ('X','X');"` → `ERROR 1142 (42000): INSERT command denied`
- [x] DDL 被拒：`... -e "CREATE TABLE t(a int);"` → 1142 / 1044
- [x] `uv run python test_agent_e2e.py` 6 个问题全部通过
- [x] 日志中 dw 连接用户为 `dw_reader`

> 附：验收中发现并热修 D1（测试脚本未传 thread_id），详见 progress.md

**回滚**：`db_dw.user` 改回 root

---

## T3 · 基线纠偏

**目标**：活动文档不再出现 TEI / 8081 / 13 节点。

**改动（逐条）**
1. `openspec/project.md:50` TEI 行 →
   `| Embedding 推理 | 本地加载（HuggingFaceEmbeddings） | 进程内推理，无独立服务 |`
2. `openspec/project.md:65` `13 节点固定` → `12 节点固定`，并在流程图后加：
   `> 节点数以 app/agent/graph.py 的 add_node 为准（12 个）；validate_sql 失败走 correct_sql 回环。`
3. `openspec/config.yaml:14` 技术栈列表删除 `TEI`，改为「本地 BGE」
4. `openspec/config.yaml:17` `13 节点` → `12 节点`
5. `openspec/changes/foundation-layer/specs/t2-docker-infra.md`：
   - 删第 19 行 tei 服务行；标题「5 个服务」→「4 个服务」
   - 删第 28 行 TEI 模型描述
   - 第 45 行验收去掉 `8081`
   - 删第 47–51 行「检查 Qdrant 配置与 TEI」整段（保留 Qdrant 维度断言）
6. `openspec/changes/foundation-layer/specs/t3-config.md`：
   - embedding 示例改为 `model` + `model_path`（`E:/学习/智数/models/BAAI/bge-large-zh-v1___5`），删除 `host/port`
   - 第 82 行验收补 `app_config.embedding.model_path`
7. 全量复查：`Get-ChildItem openspec -Recurse -File | Where-Object { $_.Extension -in '.md','.yaml' } | Select-String -Pattern 'TEI|8081'`，`archive/` 内命中可保留
8. progress.md 记录 T3
9. changes/foundation-layer/specs/t5-client-managers.md：
   - 「不再依赖 TEI HTTP 服务」→「不再依赖远程 embedding HTTP 服务」
   - 「不依赖 TEI 服务（无网络请求）」→「不依赖远程 embedding 服务（无网络请求）」
10. changes/api-interface/proposal.md：
   - 「文档用 HuggingFaceEndpointEmbeddings（远程 TEI）」→「文档用 HuggingFaceEndpointEmbeddings（远程推理服务）」
11. openspec/reference/docker-compose.yml 第 4 行注释：
   - 「不再依赖 TEI 服务」→「不再依赖远程 embedding 服务」

**验收**
- [x] `Get-ChildItem openspec -Recurse -File | Where-Object { $_.Extension -in '.md','.yaml','.yml' } | Where-Object { $_.FullName -notmatch 'harden-closeout' } | Select-String -Pattern '\bTEI\b|8081|13 节点'` 无输出
- [x] project.md 节点名与 graph.py 的 12 个 add_node 一一对应
- [x] 三份修订后的文档（project.md / config.yaml / t2）内容自洽，无残留「5 个服务」

**回滚**：按 progress.md 记录手工改回

---

## T4 · 交接文件 + 归档

**改动**
1. 新建根 `AGENTS.md`（内容见下）
2. 四个已完成变更移入 `openspec/changes/archive/`：`foundation-layer`、`meta-knowledge-base`、`lingxi-agent`、`api-interface`
3. 每个归档变更补 `verification.md`（模板见下），不改原 `tasks.md` 勾选
4. progress.md 记录 T4

`AGENTS.md` 内容：

````markdown
# 数仓灵犀 · 交接说明（给 AI 与新人）

## 项目一句话
NL2SQL + RAG：中文提问 → 三路召回元数据 → LLM 生成 SQL → 校验/纠错 → 执行 → SSE 流式返回 → React 可视化。

## 开始前必读（按顺序）
1. `openspec/project.md` — 边界与 5 类铁律
2. `openspec/config.yaml` — 硬约束摘要（LLM 的 context）
3. `openspec/specs/` — 基线契约（sse-protocol / query-api / sql-security）
4. 当前变更 `openspec/changes/<name>/`：proposal → design → specs → tasks

## 五条铁律
1. **A1** 生成的 SQL 只允许 SELECT；DML/DDL 必须被拦截，绝不执行
2. **A3** dw 库用只读账号 + 应用层白名单，双层防御
3. **E2** SSE 四字段 `stage / sql / result / error` 不可改名、不可增删
4. **E4** 多轮记忆以 `thread_id` 区分，chat_history ≤ 5 轮
5. **K1** 知识库构建幂等（清空重建，重复执行不产生重复数据）

## 工作流
```
propose（写变更）→ 人工 review → apply（逐任务实现 + 验收）→ verify → archive
```
禁止跳过 review 直接改代码；禁止跳过验收直接勾选。

## 禁止清单
- ❌ 改 SSE 字段名，或推送未在 `sse-protocol.md` 登记的字段
- ❌ 跳过 `validate_sql` 直接 `execute_sql`
- ❌ 用 root 连 dw 库
- ❌ 在项目里写明文密钥
- ❌ 删除或绕过 `filter_table` / `filter_metric`
- ❌ 直接改 `openspec/specs/` 基线（必须走变更）
- ❌ 手改 `archive/` 下的历史文档

## 验证命令
```powershell
cd data-lx-agent
uv run python -c "from app.conf.app_config import app_config; print(app_config.db_dw)"
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
uv run python test_agent_e2e.py
cd frontend; npm run dev    # 或 npm run build
```

## 目录速查
```
openspec/            规格（project.md / config.yaml / specs / changes）
data-lx-agent/app/   agent / api / clients / core / models / repositories / services
data-lx-agent/conf/  app_config.yaml（含 env 引用）/ meta_config.yaml
data-lx-agent/frontend/  React + Echarts
```

## 当前状态
- 已完成：第 5/6/7 章 + 三个升级（已归档）
- 进行中：`harden-closeout`
- 下一步：`persist-conversations` → `eval-baseline` → `init-version-control`
````

`verification.md` 模板：

```markdown
# 验收结论：<变更名>

| 项 | 内容 |
|---|---|
| 验收日期 | YYYY-MM-DD |
| 实现范围 | T… – T… |
| 证据来源 | E2E 报告 / 集成测试输出 / 日志摘要 |
| 通过项 | … |
| 未覆盖 / 已知缺口 | … |
| 对应基线 | `openspec/specs/*.md` |
```

**验收**
- [x] 根 `AGENTS.md` 存在，八个章节齐全
- [x] `openspec/changes/` 下除本变更外无其他未完成变更（四个已完成变更已归档）
- [x] 每个归档变更含 proposal / specs / tasks / verification（4 个新归档变更齐全；upgrade 三份 verification 未补，如实记录）
- [x] `AGENTS.md` 里的验证命令可执行

**回滚**：目录移回 `changes/`

---

## 分批 apply 建议

| 批次 | 任务 | 说明 |
|---|---|---|
| B1 | T1 | 安全优先，独立可验 |
| B2 | T2 | 改完跑一次 E2E |
| B3 | T3 + T4 | 纯文档，可并行 |

**Done 定义**
- [x] proposal.md 验收总纲 6 条全部满足
- [x] progress.md 有 T1–T4 四条记录
- [x] E2E 6 个问题仍全绿
