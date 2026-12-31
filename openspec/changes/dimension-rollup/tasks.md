# 任务清单 dimension-rollup

## 一、conf/dimension.yaml

- [x] 大区 `dim_filter: {level: 2}` → `rollup: {from_level: 4, to_level: 2, "on": path_prefix}`
- [x] 省区 `dim_filter: {level: 3}` → `rollup: {from_level: 4, to_level: 3, "on": path_prefix}`
- [x] 两条 note 重写：「已用 rollup 两跳上卷；正确写法 …；不要 WHERE dim_org.level=2（门店挂 level=4 → 恒 0）」
- [x] 头部字段说明补 `rollup`（与 dim_filter 互斥），校验范围补 `level` / `path`
- [x] `"on"` 键加引号（YAML 1.1 会把裸 `on` 解析成布尔 True，PyYAML 实测踩到）

## 二、app/agent/dimension_map.py

- [x] `load_dimensions()` 读 `rollup`（缺省 None，旧 yaml 不炸）
- [x] 合法性校验：from_level/to_level ∈ 1..4 且 `from_level > to_level`、`on` 非空、
      与 `dim_filter` 互斥、必须有 `bridge` → 非法 raise `DimensionDeclarationError`
- [x] `_join_hint()` 加 rollup 分支（指定 fact_table 分支）
- [x] `_join_hint()` 加 rollup 分支（table=None 通用分支）
- [x] `_referenced_columns()` 纳入 `dim_table.level` / `dim_table.path`（供 validate）

## 三、app/agent/nodes/plan_analysis.py

- [x] `_dim_params()` 大区/省区的 `level` 改读 `rollup.to_level`（旧 yaml 兜底 2/3）
- [x] 模块 docstring 的「大区/省区为什么不能用 dim_org.level 过滤」段补 `dimension-rollup` 注记

## 四、tests

- [x] `test_load_dimensions_shape`：dim_filter 断言 → rollup 断言（含 `dim_filter == {}`、其他维度 rollup None）
- [x] `test_join_hint_builds_two_hop_rollup_for_org`：新两跳上卷文案；断言**不再出现**「先 WHERE dim_org.level」
- [x] 新增 `test_join_hint_rollup_without_fact_table`（table=None 分支）
- [x] 新增 `test_rollup_valid_declaration_loads`（合法 rollup 加载）
- [x] 新增 `test_rollup_invalid_levels_rejected`（from_level<=to_level / 越界 / 缺 on / 与 dim_filter 并存）
- [x] 新增 `test_dim_params_reads_rollup_to_level`（真实声明 2/3；临时声明 to_level=1 跟着变）
- [x] 全量 `pytest tests/ -q` → 439 passed（原 435 + 4）

## 五、验证

- [x] 真实服务 smoke：hq_admin token → 「2026 年 11 月全国五大区销售额从高到低排名」
      → 华东 47823054.10 / 华南 29310662.30 / 西南 17789828.75 / 华中 15859277.29 / 华北 13591954.68
      → 输出 5 行全对（58.2s）；**但最终 SQL 是 `correct_sql` 改写后的等价写法**
      `JOIN dim_org r ON r.org_id = SUBSTRING_INDEX(s.org_id,'-',1) AND r.org_type = '大区'`
      （模型第一版生成了 rollup 写法 `JOIN dim_org AS anc ON anc.level = 2 AND c.path LIKE CONCAT(anc.path,'%')`，
      被 `fanout_guard` 拦：dim_org 唯一键是 org_id，level/path 非唯一——**既有行为，非本次回归**，
      见 sql-security 基线 C43/C44 同一条链路）
- [x] `run_eval --file eval/cases_explore.yaml --only P09 --runs 3` → **3/3 PASS**
      （`eval/results/20261231-161357.json`；各轮方式：r0 `region_name`/`anc`、r1/r2 `SUBSTRING_INDEX`，结果一致；
      另实测「旧写法 `WHERE o.level=2` → `[]`」与「新 rollup 写法 → 五区有值」的反证）
- [x] M5-3 同法：M5-3 不在 `cases_explore.yaml`（仅 smoke 问句）→ 走真实服务 smoke
      「2026 年 11 月各大区各品类销售额」→ **不再空结果**（维度根因已除），但 **仍 3024 超时**
      （走 `fact_order_line` 明细月度聚合，属 M5 规模面 / KB 无 `dws_store_cate_day`，本变更不修）
- [x] 回归 `run_eval --file eval/cases_chain.yaml --only C28,C41,C42 --runs 1` → **3/3 PASS**
- [x] `scripts/check_contracts.py` 八条 PASS
- [x] `scripts/check_evidence.py --specs` → 55/23/0/78 PASS
- [x] `scripts/check_contracts.py --self-test` PASS

## 六、文档同步（不夹带 spec delta）

- [x] `AGENTS.md` 单测条数 `435 → 439`（探针⑥ 机械校验）
- （归档时由 Owner 侧更新 roadmap/11 待升级项标 ✅ —— 不属本变更，故不列复选框）

## 七、收尾（2026-12-31）

- [x] `conf/meta_config_chain.yaml:16` `dim_org.level` description
      「组织层级序号，1 总部到 5 门店。」→「组织层级序号，1 总部到 4 城市（无门店层）。」
- [x] 重建知识库 `build_meta_knowledge -c conf/meta_config_chain.yaml`
      → table_info=10 / column_info=72 / 72 字段向量 / value_info=358 / metric_info=24 / column_metric=45 / 17 指标向量
      → 已验证新文字落地：MySQL `column_info.description` 与 Qdrant payload 均为新文字；
      探针② 仍 72/72、17/17
- [x] `openspec/roadmap/11-进度总览.md` 待升级项表末（:234）新增 fanout 误拦行（未关闭，等第二例）
- [x] 重数并同步计数：数据行 77→78、有效 68→69、阶段三 55→56
      → `TEMP-work-plan.md` 五处（:5 / :26 / :542-546 / :598 / :600）按实数更新
      （`roadmap/11` 内无待升级项计数；:129/:160/:337 的 55 属「需求映射」，未动）
- [x] 验收：`pytest tests/ -q` 439 passed；`check_contracts.py` 8/8 PASS；
      `check_evidence.py --specs` 55/23/0/78；`git status --short` 已看

## 不做

- 不动 42 条基线、不动 15 条探测集、不动三态 55/23/0/78、不改 `specs/`、不改 `archive/`、不做 git 写操作
