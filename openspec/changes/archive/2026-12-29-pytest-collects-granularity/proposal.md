# `pytest_collects` 的判据粒度：从「文件有测试」到「哪几条测试」

## Why

2026-12-29 的实数统计（只读，不改文件）把一句定性判断推翻了：

| 项 | 实数 |
|---|---|
| 已登记映射总数 | **67** |
| 其中 `check: pytest_collects` | **18** |
| 这 18 条落在几个不同 `path` 上 | **10** |
| **指向「被多条共享」的文件的条数** | **12 / 18 = 66.7%** |
| 独占一个文件的条数 | 6 |
| 共享文件个数 | 4 |
| 共享最多 | `test_sql_guard.py` **5 条**；`test_metric_formula_to_agent.py` **3 条** |

**2/3 的映射压在共享文件上。** 而 `pytest_collects` 的判据只有一句：

```python
m = re.search(r"(\d+) tests? collected", out)
if not m or int(m.group(1)) == 0:
    return False, "收集到 0 个测试"
```

即**只跑 `--collect-only`，只断言「收集数 > 0」**。由此三条局限：

1. **不锁条数**：19 条删掉 1 条 → 收集到 18 条 → 照样 PASS。
2. **不支持节点 ID**：无法写 `path::test_formula_goes_into_payload`。
3. **多条映射指向同一文件时，证据强度实际上是共享的**：`test_sql_guard.py`
   上压着 5 条映射（四道防线 / 拦截对象 / AST 静态校验 / 行数上限 /
   笛卡尔积拦截），文件里任何一条测试被删，5 条映射没有一条会红。

这不是新发现的现象，是**被误记过的现象**：

`spec_verifiers.yaml`（当时 :709，现 :711 区域）的 note 写

> 与「四道防线」共用同一文件（**19 条**），不是两条独立证据。

**那个 19 是 `--collect-only` 收集到的 tests 数，不是映射条数。**
同一句话里「19」既被当成「这个文件有多少测试」的度量，
又被用来论证「两条映射的独立性」。数字被跨语境复用，
于是「文件级共享」被当成一个可以随手记在 note 里的个案，
没有上升成工具层的问题。

结果：**67 条映射里有 12 条的证据强度，取决于「某个文件里还有没有测试」这一个布尔值**，
而不是取决于「断言这条需求的那条测试还在不在」。

## What Changes

### 一、`eval_pytest_collects` 加两个**可选**字段

都不填时，行为与改动前**逐字一致**（有测试钉住，断言的是完整返回元组）。

| 字段 | 类型 | 含义 | 治哪条局限 |
|---|---|---|---|
| `min_tests` | int | 断言「该文件收集到 ≥ N 个测试」 | ① 不锁条数 |
| `node_ids` | list[str] | 逐个断言这些节点存在于收集结果里 | ② 不支持节点 ID + ③ 强度共享 |

`node_ids` 的元素两种写法都接受：

- `test_x` —— 只给测试名，在本次收集结果里查
- `path::test_x` —— 带 path 段，且 path 段允许是**仓库相对路径的后缀**
  （`tests/test_x.py` 与 `data-lx-agent/tests/test_x.py` 都命中同一个文件）
- 类方法 `path::TestK::test_a` 也支持（以**第一个** `::` 为界拆 path 段）

### 二、三个实现要点（都是踩过的坑）

**1. 用 `--collect-only -q` 的输出来解析节点 ID。**

```
tests/test_sql_guard.py::test_allows_readonly[SELECT SUM(order_amount) FROM fact_order]
tests/test_sql_guard.py::test_rejects[]
tests/test_cls.py::TestK::test_a[1]
```

**2. `parametrize` 展开必须算命中。** 匹配规则是：取收集节点的最后一段
（`::` 之后），**去掉 `[...]` 后**与 `wanted` 逐字相等。

```python
last = collected_node.split("::")[-1]
base = last.split("[", 1)[0]
return base == wanted
```

为什么这条不能省：`test_rejects` 在收集结果里是 **5 行**
`...::test_rejects[SELECT 1; DROP TABLE fact_order]` 这种形态，
**没有任何一行是光秃秃的 `::test_rejects`**。若写成逐字相等，
note 里点名 `test_rejects` 的映射会全部假 BROKEN——
而那几条恰恰是 `sql-security` 最该被点名的（4 个 Scenario 都压在它上面）。

**3. 解析不能依赖行首的文件路径前缀。**

`--collect-only -q` 输出的是**相对 rootdir** 的路径（`tests/...`），
而 mapping 里写的是**仓库相对**路径（`data-lx-agent/tests/...`）。
两者对不上是常态，强行比对只会制造假 BROKEN。
文件段只在「用户显式给了 `path::name`」时做宽松后缀校验。

### 三、给共享映射回填 `node_ids`

**只回填 note 里真正点过测试函数的条目，不猜。**

判断标准是机械的：note 里出现形如 `test_xxx` 的**具体函数名**（且该名字
能在对应文件的 `--collect-only` 结果里找到）才算点名。
「3 条直接断言：……」这种只描述行为、不给函数名的，一律不回填。

回填 5 条（全部在 `test_sql_guard.py`），跳过 7 条：

| 回填的映射键 | node_ids |
|---|---|
| `sql-security#四道防线（纵深防御） [L0]` | `test_rejects`, `test_cartesian_rejects`, `test_dangerous_function_rejected` |
| `sql-security#拦截对象（命中即拒绝，绝不允许执行）` | `test_rejects` |
| `sql-security#AST 静态校验` | `test_rejects`, `test_allows_readonly` |
| `sql-security#行数上限` | `test_ensure_limit_appends_for_detail`, `test_ensure_limit_keeps_pure_aggregate`, `test_ensure_limit_appends_for_group_by` |
| `sql-security#笛卡尔积拦截` | `test_cartesian_allows_join_with_on`, `test_cartesian_rejects` |

| 跳过的映射键 | 为什么跳 |
|---|---|
| `org-scope-auth#行级：辖域谓词 [L0]` | note 只写「6 条用例：单层 / 子查询 / CTE / …」，无函数名 |
| `org-scope-auth#行级注入规则` | 同上，且它说的就是「与上一条共用同一批测试」 |
| `metric-governance#结构化口径进入检索 payload` | note 只写「3 条直接断言」+ 行为描述 |
| `metric-governance#口径的向后兼容透传` | 同上 |
| `metric-governance#prompt 中的口径呈现` | note 写「6 条直接断言」+ 行为描述 |
| `result-invariants#结果层不变量只标记不阻断` | note 按行为面描述（「I1 真实 C02 样本」…），无函数名 |
| `result-invariants#结果层命中的透传不改 outcome` | 同上 |

跳过的每条都在 note 里补了一句
「⚠️ note 未点名测试函数，未回填 node_ids；补时先确认是哪几条。」
——**这句是给下一个人看的**：不填 ≠ 忘了，是「note 里没有可依据的名字」。

#### 7 条均已查 `tasks.md`，无据可依（2026-12-29 补记）

「从 note 里找不到函数名」之后，还试了第二个来源：**建这些映射时的那份 `tasks.md`**。
若当时的任务清单写了「测 `test_formula_goes_into_payload`」，那也算据。

逐条查了，**7 条全部无据可依**：

- `metric-governance` 那 3 条对应的 `metric-formula-to-agent`（归档
  2026-12-28）`tasks.md`「四、测试」节只写行为面——
  「payload：有 formula 写入 / 空值不写键 / 原有 5 键不变」、
  「state：**旧 payload 无 formula 键不 KeyError**」、
  「渲染：三行齐全 / 无 formula 无「口径：」行 / 不出现 `None`」、
  「警告：坪效挂 / AOV·连带率·会员渗透率不挂 / ytd 不挂」
  ——**一条函数名都没有**。它对「12 条」记得很清，但没记是哪 12 个函数。
- `org-scope-auth` 那 2 条、`result-invariants` 那 2 条：同样，`tasks.md` 里
  只有行为描述，无函数名。

**结论：保持现状。** 这 7 条停在文件级，是本变更**已知且已交代**的剩余缺口，
不是遗漏。补它们的前提是**读测试文件确认哪几条断言那条需求**，
而不是从 note 的行为描述倒推——反推会造出第二份「看起来精确、其实是猜的」证据。

## 为什么只加字段，不改 `path` 的语义

一度考虑过让 `path` 直接支持 `path::test_x` 语法（`file_contains` 那种
「一个字段承担两种语义」的路子）。否决了，理由是**迁移面**：

- `path` 已被 18 条 `pytest_collects` + 19 条 `file_contains` + 7 条 `sql`
  共用，改它的语义要同时确认三类判据都不受影响；
- 而 `node_ids` 是**新增**字段，老条目一个都不动。

代价是 `pytest_collects` 的配置形如
`path: …` + `node_ids: [...]` + `min_tests: N` 三个字段共处，
读起来不如单个字段紧凑。这个代价换的是「67 条映射的判定语义零变化」。

## 不改的东西（本变更的边界）

- **不改三态计数**：`node_ids` / `min_tests` 只影响「成立与否」，
  不影响「登记了什么类型」。实测回填前后都是 **44 / 23 / 8 / 75**。
- **不改 `check` 类型词表**：仍是五种 + `manual`，没有第六种。
- **不动 note 没点名的 7 条**：不猜，补说明。
- **不归档**：本变更留在在途状态。

## 验收（可证伪）

| # | 验收 | 结果 |
|---|---|---|
| 1 | 临时删 `test_sql_guard.py` 的 `test_ensure_limit_appends_for_detail` → 「行数上限」必须 BROKEN | ✓ 且**只有它 BROKEN**，同文件另 4 条仍 MAPPED |
| 2 | 给某条写 `min_tests` 比实际大 1 → 必须 BROKEN | ✓「收集到 19 个测试，少于 min_tests=20（差了 1 条）」 |
| 3 | 回填后 `check_evidence --specs` 仍 44 / 23 / 8 / 75 | ✓ |
| 4 | 不填新字段的既有条目行为不变 | ✓ 单测断言完整元组 `(True, "收集到 19 个测试")` |
| 5 | 单测（`check_evidence.py` 原先**零测试**，本次新建） | ✓ 14 条 |
| 6 | 八条契约探针 | ✓ PASS（含 AGENTS.md 单测条数 331 → 345） |

### 反证 1 的额外价值

删掉一条测试后 **BROKEN 只有 1 条**，不是 5 条。这一条同时证明了两件事：

- `node_ids` 起作用了（缺的那条被点名，报出「`test_ensure_limit_appends_for_detail`
  未在收集结果中找到（该文件收集到 18 项）」）；
- **改动前的情形是「5 条映射共享一个布尔值」**——若没有 node_ids，
  删掉这条测试会让 5 条映射**全部照样 PASS**，没有任何东西会红。
  这正是本变更要修的病，反证 1 是它的直接证据。

## 留下的缺口（如实记）

1. **仍有 7 条共享映射没回填**，它们的证据强度仍是文件级的。
   不是遗漏，是 note 里没有可依据的函数名。补的前提是**先读测试文件确认**
   哪几条断言那条需求，而不是从 note 的行为描述反推——反推会造出第二份
   「看起来精确、其实是猜的」证据。
2. **`node_ids` 只验「这条测试存在」，不验「它现在是绿的」。**
   `pytest_collects` 的名字就是这个意思（只 collect，不 run）。
   「测试存在但已失败」是本工具永远抓不到的，别把它当全绿证明。
3. **`min_tests` 需要一个「现在是多少」的基线才能写。**
   若某天有人**合法地**加了测试，`min_tests` 不需要改（是 ≥）；
   但若有人**合法地**删了一个不再需要的测试，`min_tests` 会假 BROKEN。
   这是「锁条数」的固有代价，写的时候要在 note 里说明为什么是这个数。
