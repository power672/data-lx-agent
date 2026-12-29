# 任务清单

## 一、三处配置/代码

- [x] `sales_per_sqm` description：删第 196 字起的 71 字（267 → 196）
- [x] 确认保留段不含任何整数（grep 逐个数过）
- [x] `customer_count` description：`量级约 100 倍` → `量级差一到两个数量级`
- [x] `prompts/generate_sql.prompt` 第 6 条：删「如 30、22」，改全称禁止

## 二、一处悬空引用

- [x] `openspec/roadmap/11` C26 脆弱性条目：原句引用改为「原句已于 2026-12-28 删除（`strip-volatile-numbers`）」
- [x] 保留「它抄了 description 里的具体天数」这个判断
- [x] **确认 `openspec/changes/archive/` 零改动**（`git status` 里 archive 下 0 个 M）
- [x] 在 `proposal.md` 写明 archive 下 5 处引用是历史证据、不是悬空

## 三、重建知识库

- [x] `uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml`
- [x] 抽查 `sales_per_sqm` payload 不含「22」「27%」「8 天」「当前数据覆盖」
- [x] 抽查 `customer_count` payload 不含「100 倍」
- [x] 核对其余 22 条 description 逐字未变（与 `HEAD` 版本比对：只有 2 条改动）

## 四、重测（核心，可证伪）

- [x] C26 跑 5 次，逐次读 SQL 判分母形态
- [x] C27 跑 5 次，逐次读 SQL 判分母形态
- [x] **按分母形态判定，不按 passed 计数**
- [x] 若有字面量：grep 确认该数字在 prompt 里是否还存在，判「抄」还是「发明」
- [x] 结果：10/10 全 `COUNT(DISTINCT ...)`，零字面量（判据成立）
- [x] 全量 `--runs 3` 复测：C26 回归到 1/3
- [x] **追查 C26 回归根因：不是抄、不是发明，是 `filter_table` 剪掉了口径要用的表**
- [x] 根因写进 `proposal.md`「但发现了更根本的缺陷」一节
- [x] 根因登记到 `roadmap/11`（新增「`filter_table` 看不见指标口径」一条）

## 五、文档

- [x] `roadmap/11` 加待升级项：表描述里的基数快照靠造数不变才成立
- [x] 全量评测 + 单测 + 八条探针
