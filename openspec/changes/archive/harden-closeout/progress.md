# progress.md · 执行留痕（harden-closeout）

> 本文件记录每个任务的执行证据（H5 约束）。任务开始前记录改前状态，完成后追加验证输出摘要。

---

## T1 · 密钥外置

- **日期**：2026-12-04
- **任务**：T1 密钥外置（目录内无真实 key；缺 key 时报错可读）

### 改动文件

| 文件 | 改动 | 改前值 |
|---|---|---|
| `data-lx-agent/conf/app_config.yaml` | 第 42 行 `api_key` | `sk-e42d****（已吊销）` → `${oc.env:DEEPSEEK_API_KEY,""}` |
| `data-lx-agent/app/agent/llm.py` | `get_llm()` 开头加空 key 校验，抛中文 RuntimeError | 无校验，直接 init_chat_model |
| `data-lx-agent/.env.example` | 新建（注释 + 占位符） | （不存在） |
| `data-lx-agent/.gitignore` | 追加 `.env.local` | 无此行 |
| `data-lx-agent/README.md` | 新增「启动前准备」小节 | 无此小节 |

### 验证命令与输出摘要

1. **缺 key 报错**：`uv run python -c "from app.agent.llm import get_llm; get_llm()"`
   → 抛出 `RuntimeError: 未设置 DEEPSEEK_API_KEY 环境变量，无法初始化 LLM。`（含 PowerShell 设置示例）
2. **设 key 接线**：`$env:DEEPSEEK_API_KEY="<旧key>"; uv run python -c "...print(type(get_llm()).__name__)"`
   → 输出 `ChatDeepSeek`
3. **构建脚本导入**：`uv run python -c "import app.scripts.build_meta_knowledge as m; print('ok')"`
   → 输出 `ok`（不需要 LLM，可正常导入）
4. **旧 key 扫描**：`Get-ChildItem -Recurse -File | Where-Object { $_.FullName -notmatch '\\(\.venv|node_modules|npm-cache|npm-global|models)\\' } | Select-String -Pattern 'sk-[A-Za-z0-9]{20,}'`
   → 无命中（旧 key 已从配置移除）

### 未完成事项（按指令延后）

- 未吊销旧 key（待用户人工到 DeepSeek 控制台处理）
- 未创建 `.env`（仅创建 `.env.example` 模板）
- 未跑 E2E

---

## T1 收尾

- **日期**：2026-12-04
- `.gitignore` 增加 `!.env.example` 例外（避免 `.env.*` 误忽略模板文件）
- `README.md` 增加乱码处理（`chcp 65001` / `$env:PYTHONUTF8="1"`）与环境变量生效时机说明
- `tasks.md` 的 T1 验收 4 项已勾选 [x]

---

## T1 补验

- **日期**：2026-12-04
- 假绿灯：`.env` 曾用 `-Encoding ascii` 写入中文占位符，实际存成 `sk-??????`（9 字符）
- `get_llm()` 只校验非空、不验证有效性，故 init 成功不代表 key 可用
- 改用真实 invoke 验证：输出「收到」
- 教训：密钥类验收必须有一次真实外部调用

---

## T2 · dw 只读账号（约束 A3 落地）

- **日期**：2026-12-04
- **任务**：T2 dw 只读账号（数据库层拒绝写操作，应用层白名单保留）

### 改动文件

| 文件 | 改动 | 改前值 |
|---|---|---|
| `data-lx-agent/mysql/init/02-dw-reader.sql` | 新建（dw_reader 仅 SELECT，密码 123456） | （不存在） |
| `data-lx-agent/conf/app_config.yaml` | `db_dw.user` root → dw_reader | `user: root` |

### 权限验证（三条错误码）

1. SELECT：`SELECT COUNT(*) FROM dim_region` → 返回 2（只读正常）
2. INSERT：`INSERT ... VALUES ('X','X')` → `ERROR 1142 (42000): INSERT command denied`
3. CREATE：`CREATE TABLE t_probe(a int)` → `ERROR 1142 (42000): CREATE command denied`
4. information_schema：可列出 dw 表（dim_customer / dim_date / dim_product），反射正常

### E2E 结论

- 6 题全部返回结果，无 Checkpointer 报错、无重试死循环
- dw 连接用户为 dw_reader（app_config 已改 + E2E 通过）

### 补充：T1 漏记

- 旧 key 已吊销，新 key 尾号 b070

---

## T2 验收中发现缺陷 D1

- 现象：6 个 E2E 全报 Checkpointer requires 'thread_id'
- 根因：升级二引入 MemorySaver 后，三个 graph.astream 调用点只补了 QueryService
- 影响面：test_agent_e2e.py:99、test_agent_mock.py:159/197
- 修复：3 处补 config（thread_id 分别为 e2e-{idx} / mock-normal-flow / mock-retry-limit）
- 定性：测试脚本缺陷，生产路径（QueryService）不受影响
- 结论：修复后 mock 2 例 + E2E 6 题全部通过

---

## T3 · 基线纠偏

- **日期**：2026-12-04
- **任务**：T3 基线纠偏（活动文档不再出现 TEI / 8081 / 13 节点）

### 改动文件清单（7 个）

1. `openspec/project.md`：Embedding 推理行 TEI → 本地加载（HuggingFaceEmbeddings）；13 节点 → 12 节点；流程图后补节点数说明
2. `openspec/config.yaml`：技术栈删「TEI、」；13 节点 → 12 节点
3. `openspec/changes/foundation-layer/specs/t2-docker-infra.md`：5 服务 → 4 服务；删 tei 表格行/TEI 要点/8081；Qdrant 段去 TEI
4. `openspec/changes/foundation-layer/specs/t3-config.md`：embedding 改 model + model_path；追加 model_path 验收
5. `openspec/changes/foundation-layer/specs/t5-client-managers.md`：2 处 TEI → 远程 embedding
6. `openspec/changes/api-interface/proposal.md`：远程 TEI → 远程推理服务
7. `openspec/reference/docker-compose.yml`：不再依赖 TEI → 不再依赖远程 embedding

### 验证命令输出

`Get-ChildItem openspec -Recurse -File | Where-Object { $_.Extension -in '.md','.yaml','.yml' } | Where-Object { $_.FullName -notmatch 'harden-closeout' } | Select-String -Pattern '\bTEI\b|8081|13 节点'` → 无命中（空输出）

### 三处额外修订（t5×2 / api-interface×1 / reference×1）

- `t5-client-managers.md` ×2：「不再依赖 TEI HTTP 服务」「不依赖 TEI 服务（无网络请求）」
- `api-interface/proposal.md` ×1：「远程 TEI」
- `reference/docker-compose.yml` ×1：「不再依赖 TEI 服务」

---

## T4 · 交接文件 + 归档

- **日期**：2026-12-04
- **任务**：T4 交接文件（AGENTS.md）+ 四份 verification + 归档

### 改动

1. 新建根 `AGENTS.md`（八章节：一句话 / 必读 / 铁律 / 工作流 / 禁止清单 / 验证命令 / 目录速查 / 当前状态）
2. 四个已完成变更各补 `verification.md`：foundation-layer / meta-knowledge-base / lingxi-agent / api-interface
3. 归档：foundation-layer、meta-knowledge-base、lingxi-agent、api-interface 移入 `archive/`

### 验证输出

- `changes/` 目录：archive、harden-closeout（仅本变更未归档）
- `archive/` 目录：7 个（api-interface / foundation-layer / lingxi-agent / meta-knowledge-base / upgrade-multi-turn-memory / upgrade-react-echarts / upgrade-sql-display）
- `verification.md` 数量：4（四个新归档变更各一份；upgrade 三份未补，如实记录）
- `AGENTS.md` 存在：True

### 说明

- upgrade-* 三份 verification.md 未补（仅补四个新归档变更），如实记录，未编造
