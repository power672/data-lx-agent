# Tasks

> **补记说明**：本变更的代码与文档先于档案落地（2026-12-24）。
> 下表中每条 `[x]` 后面附的是**已经发生的事实**（实测数字、命令输出、失败记录），
> 不是计划。凡是事后才发现判断错了的地方，都在对应条目里直说。

## 1. 先修分母（用户要求「半小时，必须最先做」）

- [x] 1.1 `roadmap/11:117` 待升级项「需求验证器映射」
  - 原：`**25 / 68 已映射**`…`MAPPED 25 / BROKEN 0 / UNMAPPED 43`
  - 改：`**25 / 69 已映射**`…`UNMAPPED 44`
  - 依据：`check_evidence.py --specs` 实测输出「基线 Requirement 共 **69** 条」

- [x] 1.2 `roadmap/11:129-131` 的分档说明
  - 原：「内部机制的 43 条仍延后（68 - 25 = 43）」
  - 改：`44 条（69 - 25 = 44）`，并追加一段「⚠️ 2026-12-24 修正分母」
  - 该段写清差的那条是 `sse-protocol#终止帧不变式 [L0]`、它只在 `L0_MAP` 不在 yaml，
    以及一句判断「分母都错的覆盖率指标，补到 100% 也没有意义」

- [x] 1.3 `roadmap/11:276` 剩余工作总览第 7 项
  - 原：「补 43 条需求映射（25/68 → 68/68）」，状态「部分完成」
  - 改：「需求映射三态化（25/69 → 40 有验证 + 21 显式无验证 + 8 待补）」，
    状态「🔄 本次变更 `needs-mapping-tristate`」

- [x] 1.4 `AGENTS.md:98` 下一步指针
  - 改：「当前下一项是第 7 项 需求映射三态化（25/69 → 40 有验证 + 21 显式无验证 + 8 待补）。」
  - 全仓复查 `grep -rn "25/68\|68/68\|43 条需求"` → 只剩本次新增的**历史说明**里那处（刻意保留）

## 2. `check_evidence.py` 加 `no_machine_check`（本变更核心）

- [x] 2.1 `CHECK_TYPES` 加值 + 两个常量
  - `CHECK_TYPES` 从 5 值扩到 6 值
  - 新增 `NO_MACHINE_CHECK_REQUIRED = ("reason", "owner")`
  - 新增 `NO_MACHINE_CHECK_MIN_REASON = 20`
  - 阈值依据写进注释：写成 `reason: 无` / `reason: 做不了` 同样能过，
    那就退化成 `manual` 的老问题；20 字约一句完整的话，足够逼出
    「属于三类里的哪一类 + 为什么不打算做」两个信息

- [x] 2.2 `eval_no_machine_check` 实现
  - 逐字段校验：非 str 或 strip 后为空 → `return False, f"no_machine_check 缺少 {field}（必填）"`
  - `reason` 长度校验：`len(reason) < 20` → `return False` 并报出实际字数
  - 通过时返回 `no_machine_check（owner=...）`，让明细列表能直接看到归属
  - docstring 写清「缺字段一律判 BROKEN 而不是通过」的理由：
    否则任何一个手滑删字段的动作都会让覆盖率悄悄变好看

- [x] 2.3 `EVALUATORS` 注册 + `eval_check` 兼容 `manual`
  - `EVALUATORS["no_machine_check"] = eval_no_machine_check`
  - `if kind == "manual": return True, "manual"` **保留原样**
  - 并加了三条注释：`manual` 是旧写法；**不要**顺手把它改成走
    `eval_no_machine_check`（那会让所有历史 `tasks.evidence.yaml` 立刻 BROKEN）；新条目一律用新类型

- [x] 2.4 `run_specs` 从三态改四态 + 自洽校验
  - `counts` 加 `NO_MACHINE`
  - 判定顺序改成：`not ok` → BROKEN；`ok 且 check in (no_machine_check, manual)` → NO_MACHINE；
    其余 → MAPPED
  - ⚠️ 关键设计：显式无验证的条目**不并入 MAPPED**。并进去会让
    「40 有验证 + 21 无验证」显示成「61 已映射」，指标立刻变成自我安慰
  - 输出加一行 `合计 N 条 = MAPPED + no_machine_check + UNMAPPED`，
    并加自洽校验：`total != len(reqs)` → 打印不符并 `return 1`
  - 明细列表单独打印「显式无机械验证明细（有归属、有理由，不计入 MAPPED）」

- [x] 2.5 改完立刻验证行为未漂移
  - 改前：`MAPPED 25 / BROKEN 0 / UNMAPPED 44`
  - 改后（yaml 未改时）：`MAPPED 21 / no_chk 4 / BROKEN 0 / UNMAPPED 44`，合计 69
  - 差 4 条正是原 `manual`，符合预期

## 3. 补 A 档 21 条（有现成验证器）

- [x] 3.1 逐条到代码里找依据，不按标题猜
  - 用三个临时探针脚本实测（跑完即删，`git status` 确认无残留）：
    ① 列全部 69 条需求与映射状态；② 验证 13 个候选 `file_contains` 字面是否真实存在；
    ③ 在 meta 库上验证 7 个候选 `sql` 判据的取值
  - 结论：13 个字面全部命中；7 个 sql 取值全部符合预期

- [x] 3.2 用了新判据 `sql`（直查库）——本文件最强判据
  - 7 条：`存储位置`（后来改为不补，见 3.6）、`唯一来源`、`指标条目结构`、
    `24 个指标的范围`、`metric_info 结构`、`链式模型元数据范围`、`指标口径（formula）`、`表级 role 词汇`
  - 实测确认的取值：`metric_info` 列数 **12**、总数 **24**、`table_info` 总数 **10**、
    停用缺 reason 数 **0**、`role` 越界数 **0**、`formula` 短别名数 **0**
  - ⚠️ **踩坑记录（已写进 yaml 文件头与相关条目）**：
    `eval_sql` 连的是 `db_chat`（chat 库），不是 meta/dw。
    查 meta 表必须写**全限定名** `meta.metric_info`；写裸 `metric_info` 会得到
    `Table 'chat.metric_info' doesn't exist` 而变 BROKEN，且报错容易被误读成「表没了」。
    实测对照：`FROM meta.metric_info` → 24；`FROM metric_info` → ProgrammingError 1146

- [x] 3.3 每条 note 写「覆盖什么 + 不覆盖什么」
  - 覆盖部分具体到测试函数名 / 用例 ID / 实测值，例：
    「14 条用例，覆盖基线全部 5 个 Scenario：越权读取 404（`test_get_other_404`）、
    owner_id 为 NULL 的历史数据（`test_get_null_owner_404_for_non_hq`）…」
  - 不覆盖部分如实写，例：「不覆盖 `rejected_reason = not_owner` 这个字段值——
    测试断言了 404，没有断言审计日志记的是哪个 reason」
  - 专项写了「刻意不断言」的，例：`24 个指标的范围` 那行明写
    「**刻意不断言启用/停用条数**——基线自己说那是数据的函数」

- [x] 3.4 补 `sse-protocol#终止帧不变式 [L0]`（原只在 `L0_MAP`）
  - `pytest_collects tests/test_silent_termination.py`（3 条）
  - note 逐个点名对应三条不变式的测试函数，并注明「本条此前只登记在 `L0_MAP` 里，
    没进本文件——两份登记表不同步的实例之一」

- [x] 3.5 补 `conversation-storage` / `eval-contract` / `metric-governance` / `sql-security` 各条
  - 其中 `metric-governance#22 个指标` 类条目全部落到 `sql` 判据上

- [x] 3.6 **降级了 5 条自认为 A 档的条目**（宁可 C 档多，也不要 A 档混进不相关测试）
  - `eval-contract#用例集`：唯一锚点是 `file_contains category: scope`，
    而基线要的「id 全局唯一 / 必含 judge+as_of / 非 refused 必须有 gold_sql」
    **一条都没测试断言** → 降 `no_machine_check`
  - `eval-contract#判定器`：现有测试只覆盖 result_set 与 ranking 两个判据的**已知取值**，
    而基线最硬的是「未知 judge 必须判失败」，没有一条测试喂未定义 judge → 降级
  - `eval-contract#门禁`：`file_contains sys.exit(2)` 只证明退出码写在代码里，
    三条退出码**全都没有测试**（没有一处跑子集并断言 returncode）→ 降级
  - `conversation-storage#写入契约`：`[:20]` 是泛切片字面（改成 `[:50]` 也命中），
    且该需求「空轮次不写」**实现里根本没有对应判断**（`add_turn` 无条件写入）→ 降级
  - `sql-security#SQL 清洗与提取契约`：四个函数**零单测** → 降级
  - 判断依据：这 5 条都属于「有字面可查，但查的字面证明不了需求」，
    正是本次要消灭的那种假映射

- [x] 3.7 最终 MAPPED = 40（19 条原真映射 + 21 条 A 档）

## 4. C 档 15 条用 `no_machine_check` 显式标记

- [x] 4.1 每条 reason 说清属于三类里的哪一类，并把缺口写进 reason
  - 纯结构条目：`query-api#验收标准（基线）`、`sse-protocol#验收标准（基线）`、
    `org-scope-auth#验收标准`、`org-scope-auth#与其它基线的关系`、
    `metric-governance#验收标准`、`#已知边界`、`conversation-storage#已知限制`、
    `retrieval-contract#已知边界`、`sql-security#验收标准（基线）`、`eval-contract#已知边界`
  - 流程约束：`metric-governance#口径变更流程 [L0]`、`retrieval-contract#变更规则 [L0]`
  - 需真实外部条件：`metric-governance#重建幂等`、`metric-governance#口径正确性的证明方式 [L0]`
  - 判据强度不足（新增的第 4 类，见 3.6）：`sql-security#SQL 清洗与提取契约`、
    `conversation-storage#写入契约`、`eval-contract#用例集`/`#判定器`/`#门禁`
- [x] 4.2 `metric-governance#验收标准` 的 reason 里**如实指出基线正文已过期**
  - 基线写「启用 = 20、停用 = 4」，实际 **17/7**（2026-12-16 停用 yoy / sssg / closure_rate）
  - 并写明判断：「这条不该被任何判据锁死，否则会逼着人去改数迁就文档」
  - ⚠️ **没有改基线正文**——那会牵动 `check_contracts` 的数字校验，属另一件事

## 5. 修 6 条假映射

- [x] 5.1 4 条 `manual` → `no_machine_check`
  - `query-api#验收标准（基线）`、`sse-protocol#验收标准（基线）`、
    `org-scope-auth#验收标准`、`org-scope-auth#与其它基线的关系`
  - `org-scope-auth#验收标准` 的 reason 顺带把两个缺口写进去
    （10 条越权用例实际只有 5 条；「结果集无未授权列」无自动断言）

- [x] 5.2 `sse-protocol#核心字段 [L0]`：`file_contains useSSE.ts` 查 `"四字段互斥"` → `no_machine_check`
  - 问题诊断：**查到的是注释**。注释改成白话它就红，字段真被混装它反而绿
  - 认真找过替代验证器，结论是找不到：`test_query_endpoint.py`（8 条）只断言
    `data: {"result"` 帧出现 / 401 无字节 / clarify 到客户端，「四字段互斥」没有一条断言
  - 要机械验证须解析每个 chunk 的键集合并断言 `|keys| == 1`，但 SSE 帧在 pytest 里
    按块到达，写出来会依赖 chunk 时序（进程内测不到，**写了是假通过**）

- [x] 5.3 `sse-protocol#文案 [L2]`：`file_contains` 查 `"text: data.stage"` → `no_machine_check`
  - 问题诊断：它证明「stage 被塞进 text 字段」，需求是「前端不得用文案做逻辑分支」。
    两件事不同，前者推不出后者
  - 「不得用文案做逻辑」是**否定性**要求，机械验证等于遍历全部前端代码找
    `if (stage ===` 之类，改个变量名就误报

- [x] 5.4 纪律确认：**没有因为「原来就有」就留着**
  - 6 条全部改判，无一条保留原判据

## 6. B 档 8 条保持 UNMAPPED（刻意不补）

- [x] 6.1 8 条确认保持未映射
  - `conversation-storage#存储位置` / `#前端契约`
  - `retrieval-contract#三路召回参数（当前值） [L1]` / `#三路缺一不可 [L0]` / `#融合规则 [L1]`
  - `semantic-slots#组织范围解析` / `#相对时间解析` / `#节点契约一致`

- [x] 6.2 **写进去又删掉的**（重要，如实记录）
  - 第一版把 `存储位置`（`sql` 查 information_schema 得 2）、`前端契约`（查 `dwx_thread_id`）、
    `三路召回参数`（查 `score_threshold: float = 0.6, limit: int = 20`）、
    `三路缺一不可`（查 `召回失败，已跳过`）、`融合规则`（`no_machine_check`）
    都登记了，实测变成 `MAPPED 48 / no_chk 18 / UNMAPPED 3`
  - **随后全部撤掉**，改为在 yaml 里写成区块注释说明「为什么不补」
  - 理由逐条：`存储位置` 的「表存在」不能冒充「不跨库写」；`前端契约` 的
    `dwx_thread_id` 是纯字面、abort 顺序零测试；`三路召回参数` 一个 `file_contains`
    只能锁三个值里的一个，且需求要的是「漂移可追溯」（流程）；`三路缺一不可` 的
    「写了这句日志」不能冒充「另两路照常返回」；`融合规则` 没有能同时喂三路的测试
  - 一句话总结（已写进 yaml）：**有字面可查 ≠ 有需求可证**

- [x] 6.3 不写占位条目
  - 写了会变成「有映射」，反而抹掉欠账的可见性
  - **UNMAPPED 必须能表示「真欠账」**

## 7. 记两条待升级项（`roadmap/11`）

- [x] 7.1 「需求映射 B 档 8 条」
  - 8 条逐条列出；写明 `detect_org`（5 Scenario）与 `detect_time`（4 Scenario）
    是**纯函数、零单测**（`grep -rn "detect_org\|detect_time" tests/` 零命中）
  - 估 3.5 天（前端契约 1 天是大头：需先建前端测试框架）
  - 优先级建议：**先补那两个纯函数**，共 9 个 Scenario，半天能做完，收益最高

- [x] 7.2 「两份需求登记表不同步」
  - `L0_MAP`（`check_contracts.py:41-54`，探针③ 用）与 `spec_verifiers.yaml`（探针⑦ 用）
    都登记「需求 → 验证器」
  - 本次已补 `终止帧不变式` 这一条（对齐了），但机制仍是两份表各写一遍
  - 另记两表键格式不同：`L0_MAP` 用能力名前缀，yaml 用完整标题（含 `[L0]` 标记）
  - 触发条件「出现第三次不同步时合并」+ 合并方案 + **别现在做的理由**
    （合并要先统一键格式，牵动探针③ 与 22 条既有映射）

- [x] 7.3 顺手修 `check_contracts.py:759` 的过期提示
  - 原：「UNMAPPED 不致命，由 `spec-traceability` 补齐」——那个变更早已归档
  - 改：「UNMAPPED 不致命，是真欠账，见 roadmap/11」

## 8. 验收

- [x] 8.1 `uv run python scripts/check_evidence.py --specs`
  ```
  MAPPED     40 条  （有机械判据且当前成立）
  no_chk     21 条  （显式声明无机械验证，见下）
  BROKEN      0 条
  UNMAPPED    8 条
  合计 69 条 = MAPPED 40 + no_machine_check 21 + UNMAPPED 8（BROKEN 0 不计入）
  [check_evidence] PASS
  ```
  与期望 **40 / 21 / 8 / 0** 完全一致

- [x] 8.2 `uv run python scripts/check_contracts.py` 七条
  ```
  [1/7] gitignore 误伤      ... OK
  [2/7] 向量点数一致        ... OK（column 72/72, metric 17/17）
  [3/7] L0 条款映射         ... OK（11 条已登记）
  [4/7] tasks 完成度        ... OK（0 个在途变更，均已完成）
  [5/7] proposal 格式       ... OK（0 个在途变更均合规）
  [6/7] 文档数字一致        ... OK（12 组数字与真值一致）
  [7/7] 证据校验            ... OK（1 个作用域通过）
  [check_contracts] PASS
  ```

- [x] 8.3 反证①：删掉某条 `no_machine_check` 的 `reason`
  - 删 `metric-governance#已知边界` 的 `reason` 三行
  - 结果：`BROKEN 1 条`，`metric-governance#已知边界 → no_machine_check 缺少 reason（必填）`，
    `[check_evidence] FAIL`，合计行变 `no_machine_check 20`、`BROKEN 1 不计入`
  - 已恢复

- [x] 8.4 反证②：删掉某条 `no_machine_check` 的 `owner`
  - 删 `retrieval-contract#已知边界` 的 `owner`
  - 结果：`BROKEN 1 条`，`retrieval-contract#已知边界 → no_machine_check 缺少 owner（必填）`，FAIL
  - 已恢复

- [x] 8.5 反证③：把某条 `reason` 缩短到 20 字以下
  - 把 `org-scope-auth#与其它基线的关系` 的 reason 改成「做不了」（3 字）
  - 结果：`BROKEN 1 条`，
    `→ no_machine_check 的 reason 太短（3 字 < 20 字），无法据此判断为何不做机械验证`，FAIL
  - 已恢复
  - 这条反证验证了「长度阈值真的在起作用」，不只是装饰

- [x] 8.6 反证④：把某条 MAPPED 的 path 改成不存在的文件
  - 把 `query-api#接口定义` 的 path 改成 `DOES_NOT_EXIST.py`
  - 结果：`BROKEN 1 条`，`query-api#接口定义 → 文件不存在: .../DOES_NOT_EXIST.py`，FAIL
  - 已恢复
  - 第一次尝试时锚点缩进写错（用了 6 空格，实际 4 空格），断言 `t.count(old) == 1` 抓到并报错，
    改用 4 空格后成功——这个断言救了一次假通过

- [x] 8.7 反证⑤：把某个 `sql` 判据的期望值改错（验证它真连库）
  - 把 `metric-governance#24 个指标的范围 [L1]` 的 `expect` 从 `"24"` 改成 `"999"`
  - 结果：`BROKEN 1 条`，`→ 实际=24 期望=999`，FAIL
  - 这条最重要：`实际=24` 说明 `sql` 判据**真的执行了查询**，不是空转
  - 已恢复

- [x] 8.8 确认没有改动任何 `app/` 下的代码
  ```
  $ git status --short
   M AGENTS.md
   M data-lx-agent/scripts/check_contracts.py
   M data-lx-agent/scripts/check_evidence.py
   M openspec/roadmap/11-进度总览.md
   M openspec/spec_verifiers.yaml
  ?? data-lx-agent/_probe_req.py          ← 临时探针，删
  ?? openspec/changes/needs-mapping-tristate/
  ```
  改动只在 `scripts/`（两个校验脚本）+ 文档 + yaml。
  `git status` 里**没有任何 `app/` 路径**。

- [x] 8.9 清理临时文件
  - `_probe_req.py` / `_probe_lits.py` / `_probe_meta.py` / `_probe_chatsql.py` 全部删除
  - 教训（第二次踩）：heredoc 里写正则时 bash/MSYS 会把 `\s` 变成 `/s`
    （路径转换），导致 `re.compile(r"^### Requirement:\s*...")` 变成 `/s*`、匹配 0 条。
    **修法：探针脚本一律用 Write 工具写成文件再执行，不用 heredoc。**

## 9. 遗留（**本次决定不做**，已记入 `roadmap/11` 待升级项）

> 这里刻意不用 `- [ ]` 编号：探针 `[4/7] tasks 完成度` 会把未勾项算成「在途变更活没干完」，
> 而这些是**已决定不做的事**，不是本变更的欠工。用普通列表，避免把「有意不做」
> 混进「还没做」。

- **B 档 8 条**（本次刻意不补，理由见第 6 章）
  - 优先级建议：`detect_org` / `detect_time` 两个纯函数先补（半天，9 个 Scenario）
  - 已记入 `roadmap/11` 待升级项「需求映射 B 档 8 条」
- **两份登记表合并**（等第三次不同步）
  - 已记入 `roadmap/11` 待升级项「两份需求登记表不同步」
- **基线正文过期数字**（`metric-governance#验收标准` 的「启用 = 20、停用 = 4」实为 17/7）
  - 本次只在 yaml 的 reason 里指出，**没改基线正文**——那会牵动
    `check_contracts` 的数字校验，属另一件事

