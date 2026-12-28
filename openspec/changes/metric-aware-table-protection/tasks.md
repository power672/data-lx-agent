# 任务清单

## 一、确定性表保护

- [x] `protected_tables_from_metrics`：从 `relevant_columns` 算受保护表（取倒数第二段）
- [x] `apply_table_protection`：整表恢复 + 补列 + 记录召回到不了的表
- [x] `filter_table` 过滤前深拷贝原貌（原地 remove 会毁掉恢复原料）
- [x] `filter_table` 读取 `state["metric_infos"]`（此前从未读）

## 二、prompt

- [x] `filter_table_info.prompt` 新增 `{metric_columns}` 变量
- [x] 新增第 4 条：口径依赖点名的表和字段必须保留
- [x] 更新 `PromptTemplate` 的 `input_variables`

## 三、验收一：确定性桩验证

- [x] 构造 `filter_table` 只返回 `['ads_store_month']` 的桩
- [x] 跑 `sales_per_sqm` 路径 → 最终 `table_infos` 含 `dws_store_day`
- [x] 补单测：整表恢复 / 补列 / 召回到不了 / 无指标时不干预（11 条）

## 四、验收二：真实重测

- [x] C26 跑 5 次，逐次记录「最终表清单 / 分母形态 / passed」
- [x] 目标 5/5 保留 `dws_store_day` 且分母用 `COUNT`
- [x] C27 跑 5 次，回归确认 strip 效果未破坏

## 五、全量评测与探针

- [x] 全量评测，记录 Gate1 / Gate2 / 全绿率
- [x] 若 C26 仍错：贴 SQL + 最终表清单，说明是表清单还是分母问题
- [x] 单测全绿（329 passed）
- [x] 八条契约探针全 PASS（不改图节点数，18 → 18）
- [x] 探针第⑥ 报「AGENTS.md 单测条数 期望 329 实际 318」→ 同步 AGENTS.md 为 329
