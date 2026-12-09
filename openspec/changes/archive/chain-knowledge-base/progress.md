# 执行进度：chain-knowledge-base（M0-5）

> 执行者：WorkBuddy　执行日期：2026-12-09
> 交付物：`conf/meta_config_chain.yaml`（新）、`scripts/check_meta_yaml.py`（只读校验）、`scripts/smoke_query.py`（一次性冒烟）
> 代码改动：T0 / T0b 各一处（`app/services/meta_knowledge_service.py`），已按裁定单独处理；其余零改动。

---

## T1–T3 表段 / 指标段 / 关联段

- 改动：新建 `data-lx-agent/conf/meta_config_chain.yaml`（10 表 73 字段 / 24 指标）；新建 `data-lx-agent/scripts/check_meta_yaml.py`
- 命令：
```
cd data-lx-agent
uv run python scripts/check_meta_yaml.py
```
- 输出：
```
[check] 配置文件 = E:\学习\智数\data-lx-agent\conf\meta_config_chain.yaml
[check] 表数 = 10
[check] 字段总数 = 73
[check] 指标数 = 24（启用 20 / 停用 4）
[check] 停用项缺 disabled_reason = 0
[check] relevant_columns 引用字段数 = 42
[check] 缺失项 = 0
[check] 结果：PASS
```
- 命令（tasks T1/T2 原验收）：
```
uv run python -c "import yaml;d=yaml.safe_load(open('conf/meta_config_chain.yaml',encoding='utf-8'));print(len(d['tables']), sum(len(t['columns']) for t in d['tables']))"
uv run python -c "import yaml;d=yaml.safe_load(open('conf/meta_config_chain.yaml',encoding='utf-8'));m=d['metrics'];print(len(m), sum(1 for x in m if x.get('enabled',True)), sum(1 for x in m if x.get('enabled') is False))"
```
- 输出：`10 73` / `24 20 4`
- 停用 4 项：
```
sell_through_rate       | 缺在售 SKU 快照，无法确定分母
out_of_stock_rate       | 缺 snapshot_inventory 库存快照数据
inventory_turnover_days | 缺 snapshot_inventory 库存快照数据
labor_efficiency        | 缺排班（在岗人时）数据
```
- 偏差与裁定（4 条）：
  1. `grain` 无字段承载（`MetricConfig` 无该键，`OmegaConf` 报 `ConfigKeyError`）→ 粒度写进 `description`（lead 接受）
  2. `fact_order_line.id` design 未列 → 不写（接受）
  3. 表级 `role` 用 `dim/fact/agg`（新增 agg）→ 接受，并补进 specs
  4. formula 短别名 → **不接受**，全部改全限定列名（见下）
- 结论：符合

### T1–T3 补丁①：formula 全限定化

- 改动：15 条 formula + 15 条 description（描述内嵌公式文本，同步替换）
- 命令：
```
sed -i -E 's/\bf\./fact_order./g; s/\bl\./fact_order_line./g; s/\bd\./dws_store_day./g; s/\bs\./dim_store./g; s/\bp\./dim_product./g; s/\bc\./dim_channel./g; s/\bt\./fact_target./g; s/\bo\./dws_store_day./g' conf/meta_config_chain.yaml
```
- 样例：
```
SUM(f.order_amount)                        -> SUM(fact_order.order_amount)
SUM(f.order_qty)/COUNT(DISTINCT f.order_id) -> SUM(fact_order.order_qty)/COUNT(DISTINCT fact_order.order_id)
```
- 残留检查：
```
\b[fldspcto]\.   -> 0
SUM(f. / COUNT(DISTINCT f. / SUM(d. / SUM(l. / SUM(s. / SUM(p. / SUM(t. / SUM(o.  -> 均 0
```
- 结论：符合

### T1–T3 补丁②：两个指标的缺陷修正 + 悬空表校验

- `store_month_rank`：formula 改为 `RANK() OVER (PARTITION BY dim_store.org_id ORDER BY SUM(ads_store_month.gmv) DESC)`；relevant_columns 补 `dim_store.store_id / dim_store.org_id`；description 改写为组织分区说明
- `target_achievement`：formula 保留 `SUM(dws_store_day.gmv)/SUM(fact_target.target_gmv)`；relevant_columns 去掉 `fact_target.target_gmv`，改 `dws_store_day.gmv / store_id / date_id`；description 写明目标取自 `fact_target(store_id, month_key, target_gmv)` 且该表不在清单内需自行 JOIN
- `check_meta_yaml.py` 新增：`relevant_columns` 的表若不在 YAML 10 表内，打印「悬空表引用：<表名>」并退出码 1
- 阳性对照（临时注入 `fact_target.target_gmv`）：
```
[check] 缺失项 = 0
[check] 悬空表引用 = 1
[check]   - 悬空表引用：fact_target
[check] 结果：FAIL
注入时 exit=1
```
- 还原后：
```
[check] relevant_columns 引用字段数 = 45
[check] 缺失项 = 0
[check] 悬空表引用 = 0
[check] 结果：PASS
还原后 exit=0
```
- 结论：符合

---

## T4（第一次）：重建失败（Decimal 序列化）

- 命令：`uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml`
- 输出（尾部）：
```
sqlalchemy.exc.StatementError: (builtins.TypeError) Object of type Decimal is not JSON serializable
[SQL: INSERT INTO column_info (id, name, type, `role`, examples, description, alias, table_id) VALUES (...)]
```
- 失败后 meta 状态（事务回滚，未被 truncate 破坏）：
```
table_info 7 | column_info 40 | metric_info 6 | metric_enabled 6 | column_metric 10
metric ids: AOV,category_penetration,customer_count,GMV,repurchase_rate,total_orders
```
- Qdrant：metric 6 / column 40（未变）；ES：`data_agent_values` = 116（未重建；`data_agent` 索引不存在）
- 结论：**不符**。原因：`examples` 取自 `DECIMAL(18,2)` 列，`Decimal` 无法写入 JSON 列；旧 dw 是 float 才没暴露。属代码问题，未改代码、未重跑，停下报告。

---

## T0：examples 的 Decimal 序列化

- 改动：`data-lx-agent/app/services/meta_knowledge_service.py`
  - import 增 `datetime`、`Decimal`
  - 新增 `_jsonable(v)`：`Decimal → str`、`datetime/date → isoformat`、其余原样
  - `examples=[_jsonable(v) for v in column_values]`
- 命令：同 T4
- 输出：
```
exit=0
为字段构建向量索引（73 个向量）
为取值构建全文索引（355 条）
保存指标信息到 meta 数据库（metric_info=24, column_metric=45）
为指标构建向量索引（20 个向量）
跳过停用指标（不向量化）：inventory_turnover_days
跳过停用指标（不向量化）：labor_efficiency
```
- meta：`10 / 73 / 24 / 20 / 45`
- Qdrant：metric 20 / column **70**（≠73）
- ES：`{"count":355}`
- examples 校验：
```
examples 非法 JSON 行数 = 0 / 73
  ads_store_month.store_id: type=list len=100 前2项=['S00001', 'S00002']
  fact_order_line.date_id:  type=list  len=30  前2项=[20261109, 20261110]
  ads_store_month.gmv:      type=list len=100 前2项=['335663.94', '109486.54']
```
- 结论：重建成功；`column` 点数少 3，原因是 `_deterministic_id("column", text)` 按纯文本去重，同名列塌陷（记于 T0b）

---

## T0b：列向量 ID 加表名

- 改动：`meta_knowledge_service.py` 一行
```
- ids.append(self._deterministic_id("column", text))
+ ids.append(self._deterministic_id("column", f"{column_info.table_id}.{text}"))
```
- 重建输出：`为字段构建向量索引（73 个向量）`；`column points: 73`
- `name = store_id` 的点：**5 个**（不是 3 个），table_id 互不相同：
```
dim_store / fact_order_line / fact_order / dws_store_day / ads_store_month
```
  > 说明：`store_id` 出现在 10 表中的 5 张；此前"3"是同文本冲突组的大小，不是该列名在库中的表数。
- 第二次重建：`column 73 / metric 20`，meta `10/73/24/20/45`，ES 355 → 幂等成立
- 结论：符合

---

## T5：幂等复验

- 命令：连续两次 `uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config_chain.yaml`
- 两次结果并列：

| 计数 | 第一次 | 第二次 |
|---|---|---|
| table_info | 10 | 10 |
| column_info | 73 | 73 |
| metric_info | 24 | 24 |
| metric_enabled | 20 | 20 |
| column_metric | 45 | 45 |
| Qdrant column / metric | 73 / 20 | 73 / 20 |
| ES `data_agent_values` | 355 | 355 |

- 结论：符合

---

## T6：冒烟 3 问（真实链路，无 mock）

- 启动：`uv run --env-file .env fastapi dev main.py`（`/health` → `{"status":"ok"}`）
- 脚本：`scripts/smoke_query.py`（httpx.stream 解析 SSE，输出一行 JSON）
- Q1 `smoke-1`：华东大区上周销售额多少
```
SQL: SELECT SUM(d.gmv) AS gmv FROM dws_store_day d
     JOIN dim_store s ON d.store_id = s.store_id
     JOIN dim_org o ON s.org_id = o.org_id
     WHERE o.parent_id = 'R01' AND d.date_id BETWEEN 20261201 AND 20261207;
结果: [{"gmv": null}]         gold: 3319484.28        偏差: 不可计算（NULL）
```
- Q2 `smoke-2`：长沙门店 2026 年 11 月销售额排名前三
```
SQL: SELECT s.store_name, SUM(a.gmv) AS gmv FROM ads_store_month a
     JOIN dim_store s ON a.store_id = s.store_id
     WHERE s.city = '长沙' AND a.month_key = '2026-11'
     GROUP BY s.store_id, s.store_name ORDER BY gmv DESC LIMIT 3
结果: 长沙老城区店 435322.45 / 长沙高铁站店 333497.35 / 长沙大学城店 295693.56
gold: 同左                                                        偏差: 0
```
- Q3 `smoke-3`：膨化品类 2026 年 11 月销售额占比多少
```
SQL: SELECT SUM(CASE WHEN category_l1 = '膨化' THEN amount ELSE 0 END) / SUM(amount) * 100 AS category_share
     FROM fact_order_line WHERE date_id >= 20261101 AND date_id <= 20261130;
结果: 18.771134            gold: 18.77            偏差: 0.001134
```
- Q1 归因（实测）：
```
门店挂载层级: [(4, 100)]          # 100 家门店全部挂城市层，parent_id='R01' 命中 0 行
R01 path 1201-1207 -> (273, 3266111.70)
R01 path W49       -> (273, 3319484.28)
周键: W49 = 20261130-20261206（模型取 20261201-20261207，起止各晚 1 天）
```
- 测量口径说明：gold 用 `asyncmy`（utf8mb4）执行；`docker exec mysql -e "…='长沙'…"` 因控制台编码会得到空结果/0.00，属假结果，已弃用。gold SQL 未改动。
- 结论：Q2 精确、Q3 在容差内；Q1 失败（口径缺陷 + 相对时间缺失），无 error 事件

---

## T6b：补 4 处字段描述（只改 YAML）

- 改动 `conf/meta_config_chain.yaml`：
```
dim_org.parent_id  -> 父节点ID，仅表达树结构；下属门店不直接挂在其下，勿用 parent_id 过滤门店。
dim_org.path       -> 组织路径，前缀匹配取某节点下全部下属门店，如 o.path LIKE '/HQ/R01/%' 表示华东大区全部门店。
dim_date.date_id   -> 日期唯一标识，yyyyMMdd 整数。周统计请用 week_key，不要用 date_id 区间近似。
dim_date.week_key  -> ISO 周键，如 2026-W49。自然周口径直接使用该字段（如 2026-W49），不要自行推算日期区间。
```
- 校验：`check_meta_yaml.py` → `表 10 / 字段 73 / 缺失 0 / 悬空 0 / PASS`
- 重建：`为字段构建向量索引（73）/ 为取值构建全文索引（355）/ metric_info=24, column_metric=45 / 为指标构建向量索引（20）`
- 计数：meta `10/73/24/20/45`；Qdrant `column 73 / metric 20`
- 描述已落库（meta 与 Qdrant payload 均核对）：
```
dim_org.path -> 组织路径，前缀匹配取某节点下全部下属门店，如 o.path LIKE '/HQ/R01/%' 表示华东大区全部门店。
```
- Q1 重跑：
```
SQL: 与 T6 逐字相同（仍 o.parent_id = 'R01'，仍 20261201-20261207）
结果: [{"gmv": null}]        gold: 3319484.28
```
- 结论：**不符**——提示已进知识库，但模型未采纳；org 仍非 `path LIKE`，时间窗仍错（标 M2 待解决）。属提示词/列级召回侧（`app/**`、M1/M2 范围），不在 T6b 允许改动范围。

---

## 收尾状态

- 服务已停止；`scripts/smoke_query.py` 为一次性脚本
- 未改 gold、未改 `conf/meta_config.yaml`、未改 `app/agent/nodes/**`
- 遗留：L-1 组织范围解析、L-2 相对时间、L-3 提示词对结构性事实无效（详见 `verification.md`）
