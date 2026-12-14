# Design · scope-l1（M1b-2）

## 1. 列用属性、指标用角色：为什么不对称

列级与指标级的判据来源不同，是有意为之：

| 层 | 判据 | 来源 |
|---|---|---|
| 列 | 敏感级别 ∈ 身份允许集合 | 列的事实（`COLUMN_SENSITIVITY`，P2 迁入 `meta.column_info`） |
| 指标 | `role ∈ metric_info.visible_roles` | 基线的 P2 条款明确如此 |

指标侧不改属性制，理由：`visible_roles` 是基线与 `metric-governance` 已定的契约，
改成级别制属独立变更，不在本变更范围。

风险留给将来：新增角色时，指标侧要改 `visible_roles` 数据，列侧要改 principals 属性，
两处都要动。已在 roadmap/11 记为已知不便。

## 2. 为什么删掉 `*` 通配

`column_allowed` 一度保留 `if "*" in allowed: return True`，理由是「兼容旧 token」。

这个理由站不住：通配等于**默认放行**，与安全开关默认关的原则直接冲突。
更麻烦的是删除通配后 `["*"]` 的语义会变成「什么都不允许」（连 public 都不可见）——
一个看起来像放行、实际全禁的值。

处置：删掉通配，并把所有会产生 `["*"]` 的兜底默认值改成 `public`（最小权限）：

| 位置 | 旧默认 | 新默认 |
|---|---|---|
| `app/core/auth.py` `decode_token`（cols 缺失） | `["*"]` | `["public"]` |
| `eval/run_eval.py` `_load_principals` | `["*"]` | `["public"]` |
| `scripts/mint_token.py` persona 模式 | `["*"]` | `["public"]` |
| `scripts/mint_token.py` 手动模式 | `["*"]` 硬编码 | `--cols` 参数，缺省 `public` |

## 3. 为什么「引用不可见列即拒」要在执行前

按 M1b-2 前一批的实现，franchisee 问成本时的行为是：
召回层已剔除 cost 列，模型仍硬编 `SUM(f.cost)`，SQL 正常执行，结果被裁后推 `scope_notice`。

这留下两个问题：

1. **存在性泄露**：`WHERE cost > 100` 这类查询不会在投影里出现 cost，
   结果裁剪完全看不到它，但 SQL 已经真的按成本过滤了数据。
2. **中间态难解释**：用户问「成本」，得到的是一张只有门店名的空壳表 + 一条提示，
   语义上应是「你不能问这个」，而不是「问了但没给你看」。

所以判据前移到 `execute_sql` 拿到 SQL、尚未执行时：走 `referenced_source_columns`
收集 SQL 引用的**所有**源列（不只投影），有任一不可见就 `raise ValueError`，
走现有兜底转成 `error` 事件——不新增 `fatal_error` 路径（那是鉴权/辖域失败的语义）。

投影裁剪保留，只服务 `SELECT *`：静态不可知，只能等结果回来按真实键名判。

## 4. 列级检查放在执行前，而非生成前

列级拒绝发生在 `execute_sql` 的 1c，而不是 `generate_sql` 之后、
`sql` 帧推送之前。取舍：

- **好处**：检查点单一，且 `generate_sql` 不需要知道权限模型
- **代价**：`sql` 帧已经在 `generate_sql` 里推给了客户端，
  拒绝时客户端能看到那条 SQL（含 `cost` 列名）后才收到 error

已知边界：列名本身不算敏感数据（C17 的 clarify 文案也会点名指标），
故本批不把检查前移。若将来要求"拒绝时不得暴露 SQL"，
需要把检查移到 `generate_sql` 推送之前，那是独立变更。
