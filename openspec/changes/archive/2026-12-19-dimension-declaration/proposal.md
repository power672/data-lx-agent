# Proposal

## Why

M4（多维度算子）的第 1 步做完了「可比较性判定 + 对比窗口注入」，
第 2 步要让模型知道**某个指标能按哪些维度切**。

摸底（2026-12-19，只读）发现库里没有任何可用的维度信息，三条路都堵死：

1. **真外键 0 条**。`information_schema.KEY_COLUMN_USAGE` 实查 dw 库，
   外键约束数量为 0。主键有 22 行复合主键，但主键 ≠ 外键——
   没有「事实 → 维」的可查询路径，运行时推断维度物理上不可行。
2. **命名约定推断有假阳性**。实跑按 `x_id → dim_x` 推出 22 条关联，其中
   `snapshot_inventory.status → dim_store.status`（库存状态被当成门店状态）、
   `dws_store_cate_day.category_l1 → dim_product.category_l1`（碰巧同名）
   都是错的。这类错误不会报错，只会让模型按错误的维度分组，
   结果是**语法正确、语义错误**的数——与 C13 的扇出同一类问题。
3. **meta 库里没有维度归属**。`metric_info` 24 行，
   字段为 `id/name/description/relevant_columns/alias/formula/unit/enabled/version/`
   `effective_from/visible_roles/disabled_reason`——**没有任何维度字段**。
   而 `relevant_columns` 列的是**度量列**不是维度：GMV 只对应
   `fact_order.order_amount` 一列。`column_info.role` 是唯一隐含维度信号的字段
   （实际分布 measure 17 / dimension 34 / foreign_key 14 / primary_key 7），
   但它只说「这列是维度」，不说归属哪张维表、哪一层、哪个指标可用。

结论：**维度关系只能人写声明，机器只能校验它没写错。** 这是本变更的全部。

## What Changes

- 新建 `conf/dimension.yaml`：6 条维度声明（门店 / 城市 / 大区 / 省区 /
  一级品类 / 渠道类型）。每一条都有物理依据——`dim_column` 在 dw 里查得到，
  `key` 在事实表里存在。沿用 `conf/grain.yaml` 的「声明」模式：独立文件 +
  独立加载器，不进 `meta_config_chain.yaml`（那个被 `OmegaConf.structured(MetaConfig)`
  强约束，加字段要动 dataclass）。
- 新建 `app/agent/dimension_map.py`：
  - `dimensions_for(metric) -> list[dict]`：按指标返回可切维度
  - `dimension_section(metric, fact_table)`：拼【可切维度】段，含连接写法
  - `validate_dimensions(repository)`：**构建期校验**，逐条核对物理引用，
    任一不存在即 `raise DimensionDeclarationError`，一次列全部缺失项
- `meta_knowledge_service.build()`：把校验放在**第 0 步**，
  早于 `truncate_all`。声明错了就没必要清空已有 4 张 meta 表——
  否则校验失败后库处在半残状态，还得重建一次。
- `add_extra_context.py`：`build_scope_hint` 增加两个**可选**参数
  （`metric_infos` / `table_infos`），给了就追加【可切维度】段，
  缺省 None 时行为完全不变（既有测试只传前三个参数）。
- `graph-manifest.yaml`：`add_extra_context.reads` 补 `metric_infos` / `table_infos`
  （本变更后它真读这两个字段，声明变准确）。
- 修一处配置与事实不符：`meta_config_chain.yaml` 里 `dim_org` 的 description
  写「总部—大区—省区—城市—门店五层」，实际 `dim_org` 只有 **4 层**
  （level 1 总部×1 / 2 大区×5 / 3 省区×15 / 4 城市×25），**不含门店层**。
  `org_type` 的取值说明同样多写了「门店」。
- 新增 `tests/test_dimension_map.py`（7 条）与
  `tests/test_dimension_validation.py`（2 条）。

## What Does Not Change

- **不建第 5 张 meta 表**。`MetaMysqlRepository.truncate_all`（第 38 行）
  硬编码按外键顺序清 4 张表，加第 5 张必须同步改清空顺序，
  否则 K1 幂等性被破坏。声明放独立文件，天然幂等。
- **不新增图节点**。维度段挂在 `add_extra_context` 的 `scope_hint` 上，
  `generate_sql` 读 `scope_hint` 的位置不变。
- **不改 `generate_sql` 的提示词逻辑**，只多一段输入文本。
- **不做「按指标裁剪」的白名单**。当前 24 个指标里没有一个只能切部分维度：
  「哪个指标在哪张表上能切哪些维度」已由每个维度的 `fact_key` / `redundant`
  逐表精确表达（例如渠道类型只有 `fact_order` 支持，三张汇总表切不了）。
  再加一层按指标的白名单只会重复表达同一事实，两处必然漂。
  `metric_overrides` 留空并保留扩展位，将来真出现例外再填。
- **不修 `dim_store.status` 的枚举不符**。配置写 `open 在营 / closed 已闭店`，
  实际值只有「营业」一种。它不影响维度声明（维度用的是 `city` 不是 `status`），
  记进 `roadmap/11` 待升级项，不夹带。

## Risks

- **声明会过期**：库里改列名后，构建期校验会炸（这是设计意图），
  但**运行期不会**——`dimension_map` 只读 yaml 不读库。
  缓解：把校验挂在 `build()` 上，任何一次知识库重建都会先过一遍。
- **`dimension_section` 的事实表靠猜**：`_fact_table_hint` 只从召回的
  表名里挑 `fact_` 前缀优先者，猜错就退化为通用写法（给全部入口键），
  不会给出错误的具体列。这是保守设计——通用写法只是啰嗦，不是错误。
