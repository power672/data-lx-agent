# T1 的一半：`semantic-slots` 两条需求的 Scenario 级验证

## Why

`semantic-slots/spec.md` 的两条需求——「组织范围解析」（5 Scenario）与
「相对时间解析」（4 Scenario）——自 2026-12-10 归档以来**一条实测都没有**。
`spec_verifiers.yaml` 里这两条一直是 UNMAPPED，属于 B 档「有需求、有实现、无验证」
的真欠账，也是 `needs-mapping-tristate` 三态化时明确保留的那一类。

欠账的代价不是抽象的。这两条需求管的是「同一句话每次落到同一段辖域与同一段时间」，
是 SQL 正确性的**输入端**：组织名解析错了，查的是别人的区；时间范围解析错了，
比的是两段不该比的数据。而两者都是**无 IO 的纯函数**，
`grep -rn "detect_org\|parse_time" app/` 能直接定位，是最容易测却没测的那一类。

## 证据

| 项 | 实测 |
|---|---|
| 两条需求的 Scenario 数 | 9（组织 5 + 时间 4） |
| 补测前直接测它们的用例数 | **0** |
| `detect_org` 在 `tests/` 的引用 | 3 处，**全是注释**（`test_graph_traversal.py:66/153/171`），无一条调用 |
| `parse_time` 在 `tests/` 的引用 | 7 条（`test_resolve_time_compare.py`），但**全部是 12-18 加的双窗口功能** |
| 本需求 4 个时间 Scenario 的覆盖 | **0** |
| 是否需要 DB | 0 条（两个函数都不碰 IO） |
| `dim_org` 真实行数（level 2-4） | 45（level 2 = 5 / 3 = 15 / 4 = 25） |

**关于「零单测」这个旧说法的更正**：`roadmap/11` 与 `TEMP-work-plan` 长期写
「`detect_org` 与 `detect_time` 是纯函数、零单测（`grep -rn ... tests/` 零命中）」。
这句里有两个错：

1. **`detect_time` 这个函数不存在**，真名是 `parse_time`（`resolve_time.py:223`）。
   按错名 grep 当然零命中——那是**假零命中**，不是证据。
2. 按真名 grep，`parse_time` 有 7 条测试。只是那 7 条测的是 `analytics-period-compare`
   （12-18）加的**双窗口**（`11 月比 10 月` / `本周比上周` / 占比不误判为对比），
   与本需求 4 个 Scenario 完全不重叠。

所以欠账是真的，但记录它的那句话本身是错的。本变更一并改掉（见「任务一」）。

## 为什么要改 spec（这是本变更里最反直觉的一步）

补测试的过程中发现原 Scenario「组织优先于门店」**描述了一个不存在的行为**：

```markdown
#### Scenario: 组织优先于门店
- **GIVEN** "长沙"既是城市节点也出现在门店名中 / **WHEN** resolve_org
- **THEN** 取 level=4 城市节点，并记日志
```

读代码才知道 `detect_org` 只有**一个**候选来源：

```python
ORG_QUERY = "SELECT org_id, org_name, org_type, level, path FROM dim_org WHERE level BETWEEN 2 AND 4"
```

`dim_store` 根本不在它的视野里。所谓「组织优先于门店」不是一个**被比较的优先级**，
而是「门店压根没进候选」的必然结果——`dim_store` 里有 5 家店名叫「长沙万达广场店」
「长沙步行街店」等，但它们从未出现在任何候选集里过。

**如果照原文补测试，会写出一条永远绿的测试**：它断言「结果是城市节点」，
但无论代码怎么写（哪怕真把 `dim_store` 加进候选、再按优先级选组织），结果都还是城市节点。
这种测试给的是**假信号**——它看起来在守这条需求，实际只守住了「返回值不是 None」。

所以先改 spec，再按改后的写测试。改后的正文让断言变成两件可证伪的事：
① 命中 `matched_by == "org"`；② 候选集来源里没有 `dim_store`（按源码断言）。

### ⚠️ 标题没能改（openspec 工具层限制）

原计划把标题改成「组织名匹配只在 dim_org 内进行」。实测 `openspec 2.2.0` 三条路都堵：

| 尝试 | 结果 |
|---|---|
| `MODIFIED` 里把标题换掉 | `ERROR: MODIFIED "组织范围解析" omits scenario(s) the current spec still has: "组织优先于门店"` |
| `REMOVED` + `ADDED` 同名需求 | `ERROR: Requirement present in both ADDED and REMOVED` |
| `RENAMED Requirements` | 查 `dist/core/parsers/requirement-blocks.js`：只有需求级 `FROM:/TO:` 语法，**无 Scenario 级** |

`openspec` 的 `MODIFIED` 是整块替换语义，`validate` 与 `archive` 都会比对 Scenario
名集合，少一个旧名即判「删除了 Scenario」并拒绝。

**最终做法：标题逐字保留「组织优先于门店」，只把正文重写成可证伪的断言**，
并在正文里加一个引用块说明「这是旧措辞、为何改不动、正确理解是什么」——
避免下一个人读了这个标题又去写一条假绿灯测试。

工具层限制已登记 `roadmap/11` 待升级项「openspec 的 `MODIFIED` 不允许 Scenario 改名」。

## What Changes

- **任务一 · 两处文档修正**
  - 全仓把 `detect_time` 改成 `parse_time`。`archive/` 下的 6 处**不改**（归档即历史）
  - `semantic-slots/spec.md` 的 Scenario 4 走 **delta 重写**为
    「组织名匹配只在 dim_org 内进行」
- **任务二 · 一个真实 fixture**：`tests/fixtures/dim_org_l2_l4.json`，
  45 行，**从 `dw.dim_org` dump**（`ORDER BY level, org_id`），不手写
- **任务三 · 12 条测试**：9 条 1:1 对应 9 个 Scenario + 3 条真实行为（A / B / C）
- **任务四 · 两条映射 UNMAPPED → MAPPED**：用 `node_ids` 分别点名 7 个与 5 个函数
- **任务五 · `roadmap/11` 加 2 条待升级项**：多组织只解析第一个 / `as_of` 恒为 None

## 为什么不给节点层写测试

`resolve_org` / `resolve_time` 两个**节点**（不是纯函数）没有补测试，理由：

1. 它们的逻辑主要是 `writer({"stage": ...})` + 组装返回值，纯函数已经覆盖了判定部分
2. 节点层要 mock `runtime` / `stream_writer` / `dw_mysql_repository`——
   而 `test_graph_traversal.py` 已经用**真 graph + 桩 repository** 的方式覆盖了节点连通性，
   再写一层 mock 测试是重复且更脆
3. `check_scope_overlap`（辖域交集）属 `org-scope-auth` 的映射范围，不是本条

所以本变更只测纯函数，节点层交给已有的 `graph-traversal-test`。

## 已知未验证

- **多组织问句**（「华东和华南对比」）只解析第一个，华南静默丢弃——
  已用 `test_多组织只解析第一个_华东华南` 钉住行为，但**这是缺陷不是需求**，
  修不修另开变更
- **`as_of` 在生产路径上恒为 `None`**，`_coerce_as_of` 落到 `date.today()`——
  `test_scenario_本月` 显式传 `as_of`，测的是一个生产上不会发生的调用方式
- **`上海 / 北京 / 天津 / 重庆` 同名跨 level**（省区 + 城市各一个节点），
  取 level 小者，spec 对此**无规定**，只是实现现状
- 「上个月」不识别（词表是 `上月`）；「去年 11 月」不支持（12-18 已自认）
