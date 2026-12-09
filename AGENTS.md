# 数仓灵犀 · 交接说明（给 AI 与新人）

## 项目一句话
NL2SQL + RAG：面向连锁零售的区域经营问数，中文提问 → 三路召回元数据 → LLM 生成 SQL → 校验/纠错 → 执行 → SSE 流式返回 → React 可视化。

## 开始前必读（按顺序）
1. `openspec/project.md` — 边界与铁律
2. `openspec/config.yaml` — 硬约束摘要（LLM 的 context）
3. `openspec/specs/` — 基线契约（sse-protocol / query-api / sql-security / conversation-storage）
4. 当前变更 `openspec/changes/<name>/`：proposal → design → specs → tasks

## 八条铁律
1. **A1** 生成的 SQL 只允许 SELECT；DML/DDL 必须被拦截，绝不执行
2. **A2** 必须经 `validate_sql` 校验后才执行，不可跳过
3. **A3** dw 库用只读账号 `dw_reader` + 应用层白名单，双层防御（离线建表/造数可用 `db_dw_admin`，该账号不得出现在服务运行路径）
4. **P1** 任何查询必须注入组织辖域（`org_path` 前缀），注入失败即拒绝
5. **P2** 指标只能取自 `metric_info` 且 `enabled = true`，禁止在提示词或代码里硬编码口径
6. **E2** SSE 字段分级：`[L0]` `stage / sql / result / error` 不可删、不可改名、类型不可变；`[L1]` 扩展字段须先在 `sse-protocol.md` 登记表登记；前端必须忽略未知字段
7. **E4** 多轮记忆以 `thread_id` 区分，chat_history ≤ 5 轮
8. **K1** 知识库构建幂等（清空重建，重复执行不产生重复数据）

## 工作流
propose（写变更）→ 人工 review → apply（逐任务实现 + 验收）→ verify → archive
禁止跳过 review 直接改代码；禁止跳过验收直接勾选。
节点集合以 `add_node` / `graph-manifest.yaml` 为准（约束 D）。

## 禁止清单
- 改 L0 字段名，或推送未登记的 L1 字段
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
- 节点集合以 `app/agent/graph.py` 的 `add_node` 为准（当前 13 个，入口 guard_intent）；B1 后以 `graph-manifest.yaml` 为准
- 业务设定：自营连锁超市区域经营（5 大区 / 16 门店 / 30 商品 / 500 会员 / 5000 订单 / 6 指标）
- 评测：v1 回归集 26 条 100%（回归护栏）；v2 难例集 20 条 80.0%（48/60，三次一致）
- 会话数据存 MySQL `chat` 库；前端 thread_id 存 localStorage
- 下一步：semantic-slots（H9/H10 口径与指标选择）→ time-anchor（H11/H13 相对时间）→ eval-stability
