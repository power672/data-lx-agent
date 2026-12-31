# dimension-rollup：dimension.yaml 的大区/省区改 rollup 两跳上卷 + 修【可切维度】

## Why

`l1-capability-probe`（2026-12-31）实测抓到一条**声明与物理结构不符**的根因缺陷：

- P09「2026 年 11 月全国五大区销售额从高到低排名」r0/r1 **均返回空结果**（模型写
  `o.org_type = '大区'` / 冒烟轮写 `o.level = 2`）；M5-3「各大区各品类销售额」同样空
  （`AND o.level = 2`）；T2 首问「2026 年 11 月各大区销售额从高到低排名」同样空。
- 根因：`conf/dimension.yaml` 的大区/省区声明写的是 `dim_filter: {level: 2}` / `{level: 3}`，
  而 `dim_store.org_id` 全部指向 **level=4（城市）节点**（300 家门店实查）→
  `WHERE dim_org.level = 2` **恒 0 行**。
- `dimension_map._join_hint()` 把 `dim_filter` 渲染成【可切维度】段的
  `GROUP BY dim_org.org_name（先 WHERE dim_org.level = 2）`，模型照抄 → 空结果。
- 声明自己的 `note` 已写「⚠️ 未实现…不要直接使用本条的 dim_filter」，但 **note 不进
  prompt**，进 prompt 的是 `dim_filter` 本身。
- 代码侧 `plan_analysis._dim_params()` 早已按「两跳 + path 前缀」正确实现并验证
  （华东 37.24% / 华南 22.36%），但硬编码 `level = 2 if 大区 else 3`，与声明两处各写各的。
- `validate_dimensions()` 只校验列存在，查不出「过滤恒 0 行」这种语义错。

所以「声明侧漏了 rollup 概念」既坑了模型（【可切维度】段把模型带沟里），也让
`plan_analysis` 的 level 硬编码与声明漂移。

## What Changes

### 一、`data-lx-agent/conf/dimension.yaml`

- 大区 / 省区 的 `dim_filter: {level: 2|3}` → `rollup: {from_level: 4, to_level: 2|3, "on": path_prefix}`
  （`on` 键必须加引号——YAML 1.1 会把裸 `on` 解析成布尔 `True`）
- 两条 `note` 从「⚠️ 未实现 / 不要直接使用本条的 dim_filter」改成：
  「已用 rollup 两跳上卷；正确写法 …；**不要 WHERE dim_org.level=2**（门店挂 level=4 → 恒 0）」
- 头部字段说明补 `rollup`（与 `dim_filter` 互斥）、校验范围补 `rollup` 涉及的 `level` / `path`

### 二、`data-lx-agent/app/agent/dimension_map.py`

- `load_dimensions()` 读 `rollup`（缺省 `None`，旧 yaml 不炸）；合法性校验：
  - `from_level` / `to_level` 为 `int` 且 ∈ 1..4
  - `from_level > to_level`（层级数字越大越细：4 城市 → 2 大区）
  - `on` 非空（当前仅 `path_prefix`）
  - rollup 与 `dim_filter` 互斥；rollup 必须同时声明 `bridge`
  - 非法一律 `DimensionDeclarationError`
- `_join_hint(dim, table)` 加 rollup 分支（**table=None 的通用分支 + 指定 fact_table 分支都要对**）：
  - 指定表：`两跳上卷：{table}.store_id = dim_store.store_id；JOIN dim_org c ON dim_store.org_id = c.org_id；JOIN dim_org anc ON anc.level = {to_level} AND c.path LIKE CONCAT(anc.path, '%')；GROUP BY anc.org_name（⚠️ 不可直接 WHERE dim_org.level = {to_level}）`
  - table=None：`入口键：… → dim_org.org_id（经 dim_store.org_id 时用 dim_store.store_id 连接）；两跳上卷：事实表.store_id = …；…`（同格式）
- `_referenced_columns(dim)` 在 rollup 存在时补 `(dim_table, "level", "rollup.level")`、
  `(dim_table, "path", "rollup.path")`（供 `validate_dimensions()` 校验）

### 三、`data-lx-agent/app/agent/nodes/plan_analysis.py`

- `_dim_params()` 的大区/省区分支：`level = rollup["to_level"]`（读 `load_dimensions()` 声明；
  旧 yaml 无 rollup 时兜底 2/3），不再硬编码 `2 if 大区 else 3`
- 模块 docstring 的「## 大区/省区为什么不能用 dim_org.level 过滤」段补一行
  `dimension-rollup` 已修注记

### 四、`data-lx-agent/tests/test_dimension_map.py`

- 旧断言 `dim_filter == {"level": 2}` / `{"level": 3}` → `rollup == {from_level:4, to_level:2|3, "on":"path_prefix"}` 且 `dim_filter == {}`
- 旧断言 `"先 WHERE dim_org.level = 2" in text` → 新两跳上卷文案 + **断言不再出现「先 WHERE dim_org.level」**
- 新增：rollup 渲染（table=None / 指定表）、非法 rollup 被拒（from_level<=to_level / 越界 / 缺 on / 与 dim_filter 并存）、`_dim_params` 读 rollup 的 `to_level`（换临时声明 to_level=1 后跟着变）
- 全量 pytest：435 → 439

### 五、同步（不在本变更夹带，只记口径）

- `AGENTS.md` 单测条数 `435 → 439`（探针⑥ 机械校验）
- `openspec/roadmap/11-进度总览.md` 的 `dimension.yaml` 待升级项：归档时标 ✅（由 Owner 侧做）
- `conf/meta_config_chain.yaml:16` 的 `dim_org.level` 描述「1 总部到 5 门店」→「1 总部到 4 空间」
  是**信息层措辞**，不影响维度校验，本次不改（留待单独信息项）

## 不做 / 边界

- 不动 42 条基线（`eval/cases_chain.yaml` 一条不动）、不动 15 条探测集
- 不动三态（55/23/0/78）、不动基线名与 `specs/`
- 不改归档、不做 git 写操作、不改 `archive/`
- 不引入「JOIN dim_org r ON o.path LIKE CONCAT(r.path,'%')」不带 level 的写法
  （实测 46 行、语义错，见 2026-12-31 摸底）
