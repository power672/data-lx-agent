# 数仓灵犀 · 交接说明（给 AI 与新人）

## 项目一句话
NL2SQL + RAG：面向连锁零售的区域经营问数，中文提问 → 三路召回元数据 → LLM 生成 SQL → 校验/纠错 → 执行 → SSE 流式返回 → React 可视化。

## 开始前必读（按顺序）
1. `openspec/project.md` — 边界与 5 类铁律
2. `openspec/config.yaml` — 硬约束摘要（LLM 的 context）
3. `openspec/specs/` — 基线契约（sse-protocol / query-api / sql-security / conversation-storage）
4. 当前变更 `openspec/changes/<name>/`：proposal → design → specs → tasks

## 五条铁律
1. **A1** 生成的 SQL 只允许 SELECT；DML/DDL 必须被拦截，绝不执行
2. **A3** dw 库用只读账号 `dw_reader` + 应用层白名单，双层防御
3. **E2** SSE 四字段 `stage / sql / result / error` 不可改名、不可增删
4. **E4** 多轮记忆以 `thread_id` 区分，chat_history ≤ 5 轮
5. **K1** 知识库构建幂等（清空重建，重复执行不产生重复数据）

## 工作流
propose（写变更）→ 人工 review → apply（逐任务实现 + 验收）→ verify → archive
禁止跳过 review 直接改代码；禁止跳过验收直接勾选。

## 禁止清单
- 改 SSE 字段名，或推送未在 `sse-protocol.md` 登记的字段
- 跳过 `validate_sql` 直接 `execute_sql`
- 用 root 连 dw 库
- 在项目里写明文密钥；把真实 key 贴进对话/截图
- 删除或绕过 `filter_table` / `filter_metric`
- 调用 `graph.astream` / `graph.ainvoke` 不传 `config={"configurable": {"thread_id": ...}}`
- 把 TEI / 远程 embedding 服务写回技术栈（已改为本地 HuggingFaceEmbeddings）
- 直接改 `openspec/specs/` 基线（必须走变更）
- 手改 `archive/` 下的历史文档
- ❌ 修改任何 password 字段，或按掩码值"修正"配置（密码由外部密钥工具掩码，你看到的值可能是替身；需要变更时停下告知人）

## 验证命令
cd data-lx-agent
uv run python -c "from app.conf.app_config import app_config; print(app_config.db_dw)"
uv run python test_agent_mock.py
uv run --env-file .env python test_agent_e2e.py
uv run --env-file .env python eval/run_eval.py                          # v1 回归集（26 条）
uv run --env-file .env python eval/run_eval.py --file eval/cases-hard.yaml  # v2 难例集（20 条）
cd frontend; npm run dev    # 或 npm run build

## 目录速查
openspec/            规格（project.md / config.yaml / specs / changes）
data-lx-agent/app/   agent / api / clients / core / models / repositories / services
data-lx-agent/conf/  app_config.yaml（含 env 引用）/ meta_config.yaml
data-lx-agent/frontend/  React + Echarts

## 当前状态
- 已完成：第 5/6/7 章 + 三个升级 + harden-closeout + persist-conversations + init-version-control + add-readme + retail-rebrand + result-polish + eval-baseline + eval-hard-set + intent-guard（均已归档）
- 智能体图固定 13 节点（含图入口的 guard_intent），节点数以 app/agent/graph.py 的 add_node 为准
- 业务设定：自营连锁超市区域经营（5 大区 / 16 门店 / 30 商品 / 500 会员 / 5000 订单 / 6 指标）
- 评测：v1 回归集 26 条 100%（回归护栏）；v2 难例集 20 条 80.0%（48/60，三次一致）
- 会话数据存 MySQL `chat` 库；前端 thread_id 存 localStorage
- 下一步：semantic-slots（H9/H10 口径与指标选择）→ time-anchor（H11/H13 相对时间）→ eval-stability
