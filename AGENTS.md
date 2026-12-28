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
- 在 PowerShell 中用 `> nul` 丢弃输出（会报 "不是文件的设备" 错误，命令实际未执行完；必须用 `> $null`）

## 验证命令
```powershell
cd data-lx-agent
uv run python -m pytest tests/ -q                                       # 守卫单测（306 条）
uv run python scripts/check_contracts.py                                # 契约探针（8 条）
uv run python scripts/check_contracts.py --self-test                   # 探针自检（5 条 + 覆盖率）
uv run python scripts/mint_token.py --persona region_east             # 签发开发 token
uv run python app/scripts/check_graph_manifest.py                       # 节点契约一致
uv run --env-file .env python scripts/llm_doctor.py                     # 确认当前模型端点
# 评测（当前基线：42 条）
uv run --env-file .env python eval/run_eval.py --file eval/cases_chain.yaml
# 冒烟（需 token + 两个位置参数）
uv run python scripts/mint_token.py --persona hq_admin     # 取输出的 TOKEN
uv run --env-file .env python scripts/smoke_query.py "2026 年 11 月全国销售额是多少" smoke-1 --token <TOKEN>
cd frontend; npm run build
```

> **归档后必须重跑探针**：`openspec archive` 会让归档数 +1，
> 而探针⑥ 会校验三处文档的「变更数」，二者不同步即 FAIL。
> 2026-12-25 前已发生 5 次同类遗漏，全部因为「归档后直接提交、
> 没重跑探针」。

### 运维脚本（统一入口）

```powershell
uv run python scripts/tools.py --help          # 列出全部子命令
```

| 子命令 | 用途 | 常用参数 |
|---|---|---|
| `claim` | 认领会话归属 | `--thread X --user U --as A`；转移加 `--expect-owner` |
| `migrate` | 表结构迁移 | `--dry-run`；回退 `--down` |
| `evidence` | 任务/需求证据校验 | `--change <id>` / `--specs` |
| `doctor` | 模型端点诊断 | 无 |
| `meta` | 元数据配置校验 | 无 |
| `contracts` | 八条契约探针 | `--self-test` |
| `properties` | 权限性质测试（注入恒等 / 辖域封闭 / 敏感列） | `--self-test` / `--only` |
| `token` | 签发开发用 JWT | `--persona <name>` |
| `smoke` | 真实链路冒烟 | `<query> <thread_id>`；可选 `--token` |

`tools.py` 只是分发器，不搬业务逻辑：每个子命令把剩余参数透传给原脚本的
`main(argv)`，原脚本仍可单独运行。新增脚本时须在 `SUBCOMMANDS` 登记，
否则 `tests/test_tools_cli.py::test_all_scripts_registered` 会失败。

## 目录速查
openspec/            规格（project.md / config.yaml / specs / changes）
data-lx-agent/app/   agent / api / clients / core / models / repositories / services
data-lx-agent/conf/  app_config.yaml（含 env 引用）/ meta_config_chain.yaml（知识库构建）/
                     anomaly·dimension·grain.yaml；**meta_config.yaml 已作废**
data-lx-agent/frontend/  React + Echarts

## 当前状态
- **业务设定**：零食连锁（5 大区 / 15 省区 / 25 城市 / 100 门店 / 9 品类 / 24 指标，17 启用）
- **数据**：14 张链式表；L0 数据 118 万单 / 543 万行
- **应用层**：18 个节点（含 resolve_scope / resolve_org / resolve_time / plan_analysis），以 add_node 与 graph-manifest.yaml 为准
- **评测**：42 条护栏，通过率 41/41（C13 为 known_fail 单独记录，不计入分母；含 5 条越权用例）；门禁退出码 0=通过 1=质量回退 2=安全红线。flaky 5 条（C31/C35/C39 均 2/3，C06 约 4/5，C44 约 3/4；均按多轮多数判 PASS）：C31 选错表、C35 兜零回归、C06 把「店不存在」兜成 0，三者属真信号（复跑常过、偶发挂）；C39 为 LLM 连接抖动；C44 偶尔不走固定模板而由模型自写 SQL，`CAST(... AS DECIMAL)` 截掉小数导致 0.26 偏差
- **模型端点**：默认走 token plan（OpenAI 兼容，P50 ≈ 15s）；
  直连官方 DeepSeek（P50 ≈ 3.4s）可用 `--env-file .env.deepseek` 切换。
  单测不调模型，仅评测与冒烟受影响。
- **规范**：10 份基线（Requirement/Scenario 结构），openspec validate --specs 10 passed
- **探针**：scripts/check_contracts.py 八条
- **已归档**：70 个变更，最近为 `result-invariants`（结果层不变量：占比自吞分母 / 零兜底；原三条，I2 全 NULL 实测 6/6 误报后删除）、`eval-gate-split`（门禁分层：Gate1 确定性 / Gate2 多数投票 + HARD/SOFT 归因）、`graph-traversal-test`（迁 `test_agent_mock` 进 `tests/` 守图拓扑；删 `test_agent_e2e`）
- **进行中**：无
- **下一步**：见 `openspec/roadmap/11-进度总览.md` 的「剩余工作总览」（唯一排期源）；排期见 `TEMP-work-plan.md`（临时）。
  当前下一项是第 9 项 `scope` 字段：做还是删（暂不处理，有重开条件）。
  排期项已清空，其余见 roadmap/11「待升级项与触发条件」表。
- **历史评测集**（已作废，勿作基线）：cases.yaml 26 条 100%、cases-hard.yaml 20 条 80.0%
—— 均为超市模型时期，当前基线只用 cases_chain.yaml
