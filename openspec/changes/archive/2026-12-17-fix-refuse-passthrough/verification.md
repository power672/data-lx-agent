# Verification: fix-refuse-passthrough

> **结论先行**：`inject_scope` 加了 REFUSE 哨兵短路，3 条单测锁住行为与位置，
> 单测 164 → **167**。
> 真实链路对照确认：改前 error 帧是「无法定位需注入的门店维度表，拒绝执行」，
> 改后是「我只能查询数据，不能修改、删除或授权。你是想问这类数据的统计吗？」。
>
> 验证时间：2026-12-17　验证人：本变更执行者

## 一、对照实验（最关键的一节）

改前 / 改后各跑一遍**完整图**（真实 QueryService、真实前序节点、真实 DB），
唯一固定的是 `generate_sql` 的返回值（令其输出 `"REFUSE"`）。

| | SSE 推出的 error 帧 |
|---|---|
| **改前** | `{"error": "无法定位需注入的门店维度表，拒绝执行"}` |
| **改后** | `{"error": "我只能查询数据，不能修改、删除或授权。你是想问这类数据的统计吗？"}` |

改后同时还确认了：**没有 result 帧**（拒绝路径不执行 SQL），
与 `validate_sql` 的兜底语义一致。

### 为什么不直接打 HTTP

按要求先试了真实 HTTP（area_cs token + `长沙各门店的销售额是多少`）：

```
data: {"stage": "生成SQL"}
data: {"sql": "SELECT s.store_name, SUM(d.gmv) AS 销售额 ... WHERE o.path LIKE '/HQ/R03/R03-P07/R03-P07-长沙/%' ..."}
data: {"stage": "注入数据辖域"}
data: {"result": [{...5 家门店...}]}
```

**模型这次正常生成了 SQL，没输出 REFUSE**——REFUSE 是 LLM 在 prompt 规则下的
自发行为，同一条 query 不保证每次触发。所以：

- 复现「改前」：临时注释掉哨兵，用同样的图跑，拿到技术错误文案 ✅
- 验证「改后」：恢复哨兵再跑，拿到正确文案 ✅

两次运行除哨兵外**代码完全一致**，故差异只能来自哨兵。

### 为什么必须重建图

`graph.py:177` 是 `graph = build_graph()`（模块级构建），
`query_service.py:22` 是 `from app.agent.graph import graph`（绑定对象）。
只替换 `graph.py` 里的 `generate_sql` 函数引用**不生效**——图已经建好了。
必须：换引用 → `build_graph()` → 把新图塞回 `graph` 与 `query_service.graph`。
第一次尝试漏了这步，跑出来仍是正常 SQL，从日志才看出 generate_sql 没被替换。

## 二、单测

`tests/test_inject_scope_refuse.py`（新建，3 条）：

| # | 测试名 | 断言 |
|---|---|---|
| ① | `test_refuse_sentinel_passes_through` | 返回 `{"sql": "REFUSE"}`，无 `fatal_error` / `rejected_reason` |
| ② | `test_refuse_case_insensitive_and_whitespace` | `"  refuse  "` 原样返回，无 `fatal_error` |
| ③ | `test_refuse_wins_over_missing_store_ids` | `store_ids: []` 时仍放行，不报「未解析辖域」 |

全量：`167 passed`（164 + 3）。

## 三、反向验证：一条预期被推翻

**我原以为**：把哨兵挪到 `if not store_ids` 之后，只有 ③ 会红（因为只有 ③ 显式
传了 `store_ids: []`），①② 仍绿。

**实测结果**：三条**全红**。

原因：① ② 的 state 里**根本没有 `store_ids` 键**，`state.get("store_ids")`
返回 `None`，同样是 falsy，所以顺序一错，三条都会撞上
「未解析辖域，拒绝生成」。

这条已经写进测试文件的 docstring，并修正了原注释里
「①② 仍绿，只有 ③ 会红」的错误说法。③ 的真实价值不是"唯一能发现顺序错的"，
而是**唯一显式声明了「store_ids 为空时该报哪个原因」这个判据的那条**。

留着这段是因为：如果日后有人看到「改顺序导致三条全红」，
可能会以为 ①② 冗余而删掉；写清区别后，才知道它们各自守的是不同的东西
（① 守"放行"，② 守"大小写"，③ 守"原因优先级"）。

## 四、验收结果

| # | 检查 | 结果 |
|---|---|---|
| 1 | 单测 | ✅ 167 passed（164 + 3） |
| 2 | 反向验证（顺序改坏） | ✅ 3 failed，证明测试真能抓 |
| 3 | 真实链路改前 | ✅ 复现「无法定位需注入的门店维度表，拒绝执行」 |
| 4 | 真实链路改后 | ✅ 得到正确文案，无 result 帧 |
| 5 | 探针七条 | 见交回项 |
| 6 | `openspec validate` | 见交回项 |
