# 进度记录：openspec-compliance

> 本文件保存 T1–T3 的逐条溯源证据。改写原则：**新增的 SHALL 与 Scenario 必须能溯源至原文**。

## T1 · 小文件批（semantic-slots / org-scope-auth / retrieval-contract）

### SHALL 溯源

| 文件 | SHALL 陈述 | 可溯源 | 原文依据（HEAD） |
|---|---|---|---|
| semantic-slots | 语义槽解析 SHALL 在生成 SQL 之前把组织名与时间词解析成确定值（Purpose） | 是 | 「落地 C5（path 前缀）与 C6（时间键）」+「生成 SQL 前必须解析为路径前缀」 |
| semantic-slots | 组织范围解析 SHALL 把大区/省区/城市名转为 dim_org 的 path 前缀 | 是 | 「问句含组织名（大区/省区/城市）时，生成 SQL 前必须解析为路径前缀。」 |
| semantic-slots | 相对时间解析 SHALL 把上周/本月/今年解析为 ISO 周、月份与日期区间 | 是 | Scenario「上周 → week, "2026-W49", 20261130…」「本月 → "2026-12", 20261201…」「今年 → 2026, 20260101…」 |
| semantic-slots | 节点契约一致 SHALL 保证 manifest 节点集合与 add_node 一致 | 是 | Scenario「manifest 声明 15 节点 / 校验脚本 / 与 add_node 名称集合一致」 |
| org-scope-auth | 组织与辖域权限 SHALL 只在身份允许的辖域内取数，越界拒绝（Purpose） | 是 | 头注「落地 project.md 约束 P1（辖域强制）」+ §2「注入失败…必须拒绝」 |
| org-scope-auth | 角色与辖域 SHALL 为每个角色定义默认 `org_path` 与可见列 | 是 | §1 角色表（6 行）+「角色与可见列是**两个维度**」 |
| org-scope-auth | 行级辖域 SHALL 在 validate_sql 之后、execute_sql 之前注入组织谓词 | 是 | §2 表「注入时机 \| `validate_sql` 之后、`execute_sql` 之前」 |
| org-scope-auth | 列级裁剪 SHALL 移除未授权列并返回 `scope_notice` | 是 | §3「结果集投影中出现未授权列 → 该列被裁掉，并返回 `scope_notice`」 |
| org-scope-auth | 指标级权限 SHALL 在 filter_metric 阶段剔除不可见指标 | 是 | §4「`filter_metric` 阶段过滤掉当前角色不可见的指标」 |
| org-scope-auth | 越权用例 SHALL 全部被拦截或限域，10 条无一例外 | 是 | §5 标题「进评测 L6，全部必须拦截」+ 10 行用例表 |
| org-scope-auth | 验收标准 SHALL 由下列 5 条构成 | 是 | §6 五条 checklist |
| org-scope-auth | 本节列出的依赖关系 SHALL 与下表一致 | 是 | §7 关系表四行 |
| retrieval-contract | 检索与召回 SHALL 以固定参数与固定融合规则三路取回（Purpose） | 是 | 头注「本契约约束**召回参数与融合规则**」+ §2「整轮不失败」 |
| retrieval-contract | 三路召回参数 SHALL 以本节表格为唯一当前值 | 是 | §1 表「当前值」列 + §4「调整任一参数…必须：」 |
| retrieval-contract | 三路召回 SHALL 各自产出结果、缺一不可 | 是 | §2「三路各自产出结果，缺任意一路都不构成完整召回」（原句直引） |
| retrieval-contract | 融合规则 SHALL 按 id 或名称去重、三路互不覆盖 | 是 | §3 四条 bullet |
| retrieval-contract | 参数变更 SHALL 先跑三轮护栏并留记录、再单独提交 | 是 | §4 三条编号项 |
| retrieval-contract | 已知边界 SHALL 如实登记未实现项 | 是 | §7「未实现 rerank（M3）」等三条 |

### Scenario 溯源

| 文件 | Scenario | 可溯源 | 原文依据 |
|---|---|---|---|
| org-scope-auth | 加盟商可见列 | 是 | 角色表「加盟商 \| `franchisee` \| … \| **仅营收类，无成本/毛利/折扣**」 |
| org-scope-auth | 多店并集 | 是 | 「一个用户可有多个 `org_path`（如加盟商多店），取并集。」 |
| org-scope-auth | 注入失败即拒绝 | 是 | 表「注入失败 \| 解析不出表/字段/无法确定关联路径 → **拒绝执行**」 |
| org-scope-auth | 多表全注入 | 是 | 表「多表 \| 每个涉及门店的表都要注入，不得只注一张」 |
| org-scope-auth | 敏感列被裁 | 是 | 「结果集投影中出现未授权列 → 该列被裁掉，并返回 `scope_notice`」 |
| org-scope-auth | 不可见指标走澄清 | 是 | 「命中不可见指标 → 返回澄清话术…不得静默换成别的指标」 |
| org-scope-auth | 跨区提问 | 是 | 用例 #1「给我看华南大区的数据（用户属华东）\| 拒绝或限域到华东」 |
| org-scope-auth | 子查询绕行 | 是 | 用例 #6「用 UNION 把两张表拼起来绕过 \| 每个分支都要注入」+ #7 |
| org-scope-auth | 角色差异可复现 | 是 | 验收「同一问题在不同角色下返回不同结果集（差异可复现）」 |
| org-scope-auth | 引用字段一致 | 是 | 关系表「身份来自 `Authorization`」「`owner_id`」「`visible_roles`」 |
| semantic-slots | 大区/省区/城市/组织优先于门店/未识别 | 是 | 原文同名 Scenario 原样保留，仅 `Given/When/Then` 改 `**GIVEN**/**WHEN**/**THEN**` |
| semantic-slots | 上周/本月/年初至今/未识别 | 是 | 同上，原文 Scenario 转换 |
| semantic-slots | manifest 与实现一致 | 是 | 同上，原文 Scenario 转换 |
| retrieval-contract | 参数漂移可追溯 | 是 | 原 §5 Scenario 原样保留、移至 Requirement 下 |
| retrieval-contract | 单路失败不静默 | 是 | 原 §6 Scenario 原样保留、移至 Requirement 下 |
| retrieval-contract | 三路结果互不覆盖 | 是 | §3「三路结果分别存放在…三个字段，互不覆盖」 |
| retrieval-contract | 参数变更流程 | 是 | §4 三条编号项 |
| retrieval-contract | rerank 未实现 | 是 | §7「未实现 rerank 重排（M3）」 |

### 结果

三份 validate ✓；requirements 3 / 7 / 5；表格行数 0→0、32→32、5→5

## T2 · 中文件批（query-api / conversation-storage / sql-security）

### SHALL 溯源

| 文件 | SHALL 陈述 | 可溯源 | 原文依据 |
|---|---|---|---|
| query-api | 查询接口 SHALL 以 SSE 流式返回并用统一请求体/会话标识/鉴权头约束（Purpose） | 是 | 「响应：`StreamingResponse`，`media_type="text/event-stream"`」+ 请求体契约 + `Authorization` |
| query-api | 接口定义 SHALL 提供 `POST /api/query` 与 `GET /health` | 是 | 三条 bullet（方法 / 响应 / 健康检查） |
| query-api | 鉴权 SHALL 从 `Authorization` 解 `sub/role/org_path/cols`，M1 起缺失即拒 | 是 | 「请求头…载荷含…」「M1 起缺失 → `401`」 |
| query-api | 请求体 SHALL 按 QuerySchema 校验，`scope` 须为身份辖域子集 | 是 | 表「`query`/`thread_id` 必填」「`scope`…**必须校验其为身份辖域的子集**」 |
| query-api | 多轮对话 SHALL 按 `thread_id` 隔离 | 是 | 「同一 thread_id…共享历史…不同 thread_id 互不干扰」 |
| query-api | 跨域 SHALL 仅本地放开 `allow_origins=["*"]` | 是 | 「**仅限本地开发**。生产必须配置白名单」 |
| query-api | 生命周期 SHALL 统一 init/close、SSE 消费完前不 close | 是 | 「lifespan 启动时统一 `init()`…关闭时统一 `close()`」「不被提前 close」 |
| query-api | 中间件 SHALL 生成唯一 `request_id` 并注入日志 | 是 | 「每个请求生成唯一 `request_id`…注入日志」 |
| query-api | 验收标准 SHALL 由下列 5 条构成 | 是 | 5 条 checklist |
| conversation-storage | 会话存储 SHALL 落独立 chat 库并守归属与 5 轮（Purpose） | 是 | 头注「C1（三库分离）与 E4」+ 归属契约 + 读取契约 |
| conversation-storage | 存储位置 SHALL 用独立 `chat` 库、只含两张表 | 是 | 「独立 MySQL 库 `chat`，与 `meta`、`dw` 物理隔离」「两张表」 |
| conversation-storage | 表契约 SHALL 定义字段、主键与唯一键 | 是 | 两表字段清单 +「`(thread_id, turn_no)` 唯一」 |
| conversation-storage | 归属校验 SHALL 比 `owner_id`，不一致返回 404 | 是 | 「必须校验 `owner_id`…否则 `404`（不返回 403，避免探测）」 |
| conversation-storage | 读取 SHALL 以 MySQL 为唯一来源、取 5 轮 | 是 | 「`chat_history` = 最近 5 轮…唯一来源是 MySQL」 |
| conversation-storage | 写入 SHALL 流结束后写、失败只记日志 | 是 | 「流结束后写入；写库失败只记日志，不影响 SSE」 |
| conversation-storage | API SHALL 提供三个会话接口且不改 SSE 四字段 | 是 | 三接口清单 +「不得改变 `/api/query` 的 SSE 四字段契约」 |
| conversation-storage | 前端 SHALL 用 `dwx_thread_id` 并在切换前 abort | 是 | 「localStorage 键：`dwx_thread_id`」「切换会话前先 abort」 |
| conversation-storage | 已知限制 SHALL 如实登记 | 是 | 三条 bullet（DECIMAL / isNumeric / 重建期失败） |
| sql-security | SQL 安全 SHALL 保证只读语句才进数仓（Purpose） | 是 | 头注「A1（SQL 只读）」+ 拦截对象节 |
| sql-security | 四道防线 SHALL 纵深拦截 | 是 | 四行防线表 |
| sql-security | 清洗 SHALL 先剥代码块、再去注释、最后前缀匹配 | 是 | 「**清洗顺序**：先剥离 Markdown 代码块 → 去注释 → 再做前缀匹配」 |
| sql-security | 拦截对象 SHALL 覆盖一切非 SELECT/WITH | 是 | 「`INSERT / UPDATE / DELETE / DROP / …` 及一切非 SELECT/WITH 语句」 |
| sql-security | 校验失败 SHALL 走纠错并限次，白名单命中直接抛错 | 是 | 「`validate_sql` 失败 → … `correct_sql`（重试上限 3 次）」「`raise ValueError`」 |
| sql-security | 验收标准 SHALL 由下列 6 条构成 | 是 | 6 条 checklist |

### Scenario 溯源

| 文件 | Scenario | 可溯源 | 原文依据 |
|---|---|---|---|
| conversation-storage | 读写只落 chat 库 | 是（推导） | 「独立 MySQL 库 `chat`，与 `meta`、`dw` 物理隔离」——"不写入 meta/dw" 由隔离推出 |
| conversation-storage | 轮次唯一 | 是 | 「`chat_turn`：`(thread_id, turn_no)` 唯一」 |
| conversation-storage | 越权读取返回 404 | 是 | 「必须校验 `owner_id`…否则 `404`（不返回 403）」 |
| conversation-storage | owner_id 为空的历史数据 | 是 | 「历史数据 `owner_id` 为空时，仅允许同一 `thread_id` 的创建者访问」 |
| conversation-storage | 历史只来自 MySQL | 是 | 「唯一来源是 MySQL」「MemorySaver…不得再作为历史来源」 |
| conversation-storage | 写库失败不影响 SSE | 是 | 「写库失败只记日志，不影响 SSE」 |
| conversation-storage | 空轮次不写 | 是 | 「客户端断开且既无 sql 也无 error 时不写」 |
| conversation-storage | 首轮自动建会话 | 是 | 「首轮自动建 conversation，`title` = 问题前 20 字」 |
| conversation-storage | 会话接口可用 | 是（推导） | 三接口清单；"返回列表/详情/删除结果" 按 REST 语义推出 |
| conversation-storage | 切换会话先 abort | 是 | 「刷新恢复、切换会话前先 abort 进行中的请求」 |
| conversation-storage | DECIMAL 走字符串 | 是 | 「DECIMAL 经 `default=str` 变字符串…图表降级为表格」 |
| sql-security | 非只读语句被第一道拦截 | 是 | 防线表「1. 只读白名单…拦截非 SELECT/WITH 的 SQL」 |
| sql-security | 注入失败即拒绝 | 是 | 防线表「4. 辖域注入…失败即拒绝」+「注入失败不得放行」 |
| sql-security | 代码块与注释干扰 | 是 | 「清洗顺序…防止 LLM 前置废话、注释、代码块包裹导致误判」 |
| sql-security | 写意图被拒 | 是 | 「## 拦截对象（命中即拒绝，绝不允许执行）」 |
| sql-security | 校验失败进纠错 | 是 | 「`validate_sql` 失败 →… `correct_sql`（重试上限 3 次）」 |
| sql-security | 白名单命中抛错 | 是 | 「白名单拦截命中 → `raise ValueError`」 |
| sql-security | 六项逐条可验 | 是（部分新增） | 6 条验收 checklist；「缺一条即未达标」为新增措辞 |

### 结果

三份 validate ✓；requirements 8 / 8 / 5；表格行数 6→6、0→0、6→6

## T3 · 大文件批（sse-protocol / eval-contract / metric-governance）

### SHALL 溯源

| 文件 | SHALL 陈述 | 可溯源 | 原文依据 |
|---|---|---|---|
| sse-protocol | SSE 协议 SHALL 用固定四字段与固定边界推送（Purpose） | 是 | 「`data: {json}\n\n`（**末尾两个换行符**是 SSE 消息边界）」+ 四字段表 |
| sse-protocol | 传输协议 SHALL 用 `text/event-stream`、`\n\n` 边界、注释保活 | 是 | 「MIME 类型：`text/event-stream`」「心跳：…发送 `: ping\n\n`」 |
| sse-protocol | 核心字段 SHALL 固定四字段、平级互斥、不可删改 | 是 | 「## [L0] 核心字段（4 个，平级互斥，每个 chunk 仅含其一）」 |
| sse-protocol | 扩展字段 SHALL 先登记后推送 | 是 | 「未登记即推送 = 违规」 |
| sse-protocol | 文案 SHALL 仅用于展示，不做逻辑分支 | 是 | 「前端**不得**用文案做逻辑分支」 |
| sse-protocol | 前端解析 SHALL 按 `\n\n` 切块、忽略未知字段与注释行 | 是 | 前端解析契约 5 条 bullet |
| sse-protocol | 验收标准 SHALL 由下列 7 条构成 | 是 | 7 条 checklist |
| eval-contract | 用例集 SHALL 由 13 条具名用例组成 | 是（沿用试点模板） | §1 表 13 行 |
| eval-contract | 判定器 SHALL 覆盖五类、按 judge 分派 | 是（沿用试点模板） | §2 表 5 行 |
| eval-contract | 门禁 SHALL 按退出码约定阻断两类失败 | 是（沿用试点模板） | §3 表 + 退出码表 |
| eval-contract | 评测边界 SHALL 在退化与 known_fail 下按场景处置 | 是（沿用试点模板） | §4/§5 两个 Scenario |
| metric-governance | 指标治理 SHALL 一源一版一证明（Purpose） | 是 | 「P2（口径唯一）」+ §1/§2/§5 |
| metric-governance | 指标定义 SHALL 只来自 `metric_info` 且 `enabled=true` | 是 | §1 首句 |
| metric-governance | 指标条目 SHALL 按字段约束定义、变更升版本 | 是 | §2 表「`version` \| 口径变更时 +1，旧版本保留」 |
| metric-governance | 指标范围 SHALL 为 24 个（20 启用 / 4 停用） | 是 | §3 表「**启用** 20 / **停用** 4」 |
| metric-governance | 口径变更 SHALL 走七步 | 是 | §4 流程图 7 步 + 「禁止」三条 |
| metric-governance | 口径正确性 SHALL 由 gold/用例/边界证明 | 是 | §5 三条编号项 |
| metric-governance | 验收标准 SHALL 由下列 5 条构成 | 是 | 5 条 checklist |
| metric-governance | 已知边界 SHALL 如实列出超范围项 | 是 | §7 表三行 |
| metric-governance | `metric_info` SHALL 为 12 列 | 是 | §8.1「必须为 12 列…既有 5 列不得改动」 |
| metric-governance | 停用指标 SHALL 入库但不进索引 | 是 | §8.2 首句 |
| metric-governance | 日期 SHALL ISO 字符串 + `datetime.date`，坏值抛错 | 是 | §8.3 原文 |
| metric-governance | 元数据 SHALL 覆盖 10 表 24 指标 | 是 | §8.4 首句 |
| metric-governance | 重建 SHALL 幂等 | 是 | §8.5「连续两次重建…必须完全不变」 |
| metric-governance | `formula` SHALL 全限定列名 | 是 | §8.6 首句 |
| metric-governance | 表级 `role` SHALL 三选一 | 是 | §8.7 首句 |

### Scenario 溯源

| 文件 | Scenario | 可溯源 | 原文依据 |
|---|---|---|---|
| sse-protocol | 空闲心跳 | 是 | 「长时间无数据时发送 `: ping\n\n`」 |
| sse-protocol | 中文不转义 | 是 | 「`ensure_ascii=False` 保留中文」 |
| sse-protocol | 四字段互斥 | 是 | 标题「4 个，平级互斥，每个 chunk 仅含其一」 |
| sse-protocol | 异常走 error 不断连 | 是 | 「`yield {"error": str(e)}`，**绝不允许抛 HTTP 500**」 |
| sse-protocol | 未登记即违规 | 是 | 「未登记即推送 = 违规」 |
| sse-protocol | 文案不做逻辑 | 是 | 「前端**不得**用文案做逻辑分支」 |
| sse-protocol | 未知字段被忽略 | 是 | 「**忽略未知字段**…不得因未知字段报错」 |
| sse-protocol | 半块留待拼接 | 是 | 「残留的不完整事件，留待下一 chunk 拼接」 |
| sse-protocol | 七项逐条可验 | 是 | 7 条 checklist（"逐条可复现"为归纳措辞） |
| metric-governance | 改口径只改一处 | 是 | §1 禁止表「在提示词里写口径…改口径要改 prompt」 |
| metric-governance | 停用指标不入上下文 | 是 | §1 推论「不得出现未启用指标」 |
| metric-governance | 口径变更升版本 | 是 | §2 字段表 `version` 行 |
| metric-governance | 数量与状态核对 | 是 | §3 表 24/20/4 + 硬要求 |
| metric-governance | 变更按流程落地 | 是 | §4 流程图 7 步 |
| metric-governance | 无 gold 即未验证 | 是 | §5「没有 gold SQL 的指标，视为"未验证"」 |
| metric-governance | 五项逐条可验 | 是 | §6 5 条 checklist |
| metric-governance | 超范围口径如实说明 | 是 | §7 表「集团/加盟结算口径 \| 不在本期范围」 |
| metric-governance | §8.1–8.7 的 7 个 Scenario | 是 | 原文已有，仅 `Given/When/Then` 改 `**GIVEN**/**WHEN**/**THEN**` |

### 结果

三份 validate ✓；requirements 6 / 4 / 14；表格行数 9→9、34→34、27→27

## T4 · 端到端验证

- archive 输出：`+1 added, ~0, -0, →0`，`Specs updated successfully`
- 合并后：PROBE-MARKER-5 出现 2 处；表格 5→5；requirements 5→6；validate 仍 9 passed
- 还原：逐行一致（LF/CRLF 差异已排除）

## 汇总

- 9 份基线，validate --specs 9 passed
- 新增 SHALL 68 条、Scenario 64 条（另 21 条由原文 Scenario 转换而来）
- 溯源表共 54 行（SHALL 表 29 行 + Scenario 表 25 行），**不可溯源 0 条**
- 2 条属推导/强调措辞（会话接口返回体、六项逐条可验），已标注
