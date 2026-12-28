# 任务清单

## 一、payload 与 state（三处透传）

- [x] `MetricInfoQdrant` 加 `formula: NotRequired[str]`（含为何 NotRequired 的注释）
- [x] `_convert_metric_info_to_qdrant` 有值则写 `payload["formula"]`
- [x] 空值**不写这个键**（含 `"   "` 纯空白，用 `strip()` 判空）
- [x] `MetricInfoState` 加 `formula: NotRequired[str]`
- [x] `convert_metric_info_from_qdrant_to_state` 用 `.get()` 读，有值才写
- [x] 读侧同样 `strip()` 判空，与写侧对称

## 二、重建知识库并验证

- [x] 重建前实抓 payload，确认只有 5 个键（无 formula）
- [x] `uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml`
- [x] 重建后 17 个启用指标全部含 formula（17/17）
- [x] 抽查 ≥5 条 formula 原文
- [x] 验证「payload 无 formula 键」「formula 为空串」「formula 纯空白」三条路径都不报错

## 三、`generate_sql` 的 prompt 加「口径」段

- [x] 新增 `format_metric_infos()`，一条指标三行（名称 / 说明 / 口径）
- [x] `generate_sql` 用它替代 `yaml.dump(metric_infos)`
- [x] `_needs_date_warning()`：`COUNT(DISTINCT` **且** `date`，两条同时成立才挂警告
- [x] formula 缺失时不输出「口径：」那行，不打印 `None`
- [x] 指标列表为空时输出「（无）」，不输出 `None`
- [x] prompt 模板：指标段说明改为「每条含名称、说明，以及可选的『口径』——口径是权威公式」
- [x] prompt 模板：加生成要求第 6 条（口径里的 `COUNT(DISTINCT ...)` 不得替换成常数）
- [x] 原第 6 条 REFUSE 顺延为第 7 条

## 四、测试

- [x] `tests/test_metric_formula_to_agent.py` 12 条
- [x] payload：有 formula 写入 / 空值不写键 / 原有 5 键不变
- [x] state：**旧 payload 无 formula 键不 KeyError**（回归防线）
- [x] 渲染：三行齐全 / 无 formula 无「口径：」行 / 不出现 `None`
- [x] 警告：坪效挂 / AOV·连带率·会员渗透率不挂 / ytd 不挂
- [x] 全量单测 `318 passed`（306 + 12）

## 五、验收（核心，可证伪）

- [x] C26 跑 5 次，逐次记录分母形态
- [x] C27 跑 5 次，逐次记录分母形态
- [x] 统计「用 COUNT 的比例」
- [x] 结论按预先写定的判据填入 proposal「结论」节，**不粉饰**
- [x] **补做三组对照实验**（2026-12-28）：A+B / 只有 A / 只有 B，各组 C26·C27 各 5 次
  - 只有 A（删第 6 条）→ 9/10，且 R4 复现 `/22`（PASS 但形态错）
  - 只有 B（删口径行）→ 10/10
  - **判定：两者各自单独有效，都不充分；E4 必要性未下降**
  - 临时改动用 md5 校验恢复为零残留（`AB-TEST` 全文 grep 无命中）
- [x] 全量评测 `--runs 3`（Gate1 / Gate2 / 全绿率）
- [x] 八条探针 PASS

## 六、description 与 formula 的矛盾抽查

- [x] 24 条逐条比对
- [x] 逐条列出「明显矛盾」的（结果：0 条）
- [x] 列出「格式差异但不矛盾」的（2 条：`category_share` 反引号、`yoy` 加粗）
- [x] 列出「description 未含 formula 原文」的（2 条：`customer_count` / `store_month_rank`）
