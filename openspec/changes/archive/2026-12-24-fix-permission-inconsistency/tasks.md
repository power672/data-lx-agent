# Tasks

> **补记说明**：本变更的代码与测试先于档案落地（2026-12-24）。
> 下表中每条 `[x]` 后面附的是**已经发生的事实**（实测数字、命令输出、失败记录），
> 不是计划。凡是事后才发现判断错了的地方，都在对应条目里直说。

## 1. 列可见性（例 1）

- [x] 1.1 `column_allowed` public 恒放行
  - `app/agent/scope_columns.py:51`，判据改为：
    `level = column_sensitivity(column)` → `if level == PUBLIC: return True`
    → `return level in set(allowed or ())`
  - 签名从 `(name: str, allowed: set[str])` 改为 `(column: str, allowed: Iterable[str])`
  - 修前 `column_allowed('store_name', set()) == False`，修后 `True`
  - 非空集合行为不变，逐条实测：
    | allowed | 列 | 修前 | 修后 |
    |---|---|---|---|
    | `set()` | `store_name`(public) | False | **True** |
    | `set()` | `cost` | False | False |
    | `{"public"}` | `cost` | False | False |
    | `{"*"}` | `gmv`(public) | False | **True** |
    | `{"*"}` | `cost` / `cost_price` | False | False |
    | `{"cost"}` | `cost` | True | True |
  - 依据：模块 docstring 写「身份集合为空 → **除 public 外**全部不可见」，
    `auth.py:105` 注释担心「空集合让所有列不可见（含 public），语义错乱」——
    修前代码与这两处**都相反**
  - 连带：`test_scope_columns.py` 两条既有测试同步更新
    （`test_empty_allowed_still_allows_public` / `test_star_no_longer_wildcards`），
    理由写进各自 docstring；`cost` 相关断言一条未动

- [x] 1.2 `_scope_cache` 加 TTL 60s（4 条依据注释）
  - `app/agent/nodes/resolve_scope.py:41` `SCOPE_CACHE_TTL = 60.0`，上方 21 行注释
  - 缓存类型 `dict[(role, paths), list[str]]` → `dict[(paths,), (list[str], float)]`
  - key 去掉 `role`：`store_ids` 只由 path 决定，`role` 不进 SQL，只用于日志
  - 依据四条：① 正确性兜底非性能优化（查一次 < 5ms，全表百来行，
    真要性能正确答案是去掉缓存）② 60s 量级依据是 `dim_org`/`dim_store`
    是维度表、变更方式是跑迁移脚本、无在线实时写入 ③ 选 0（不缓存）会让
    同一进程每请求 3 次查库、评测一轮 41 条 = 82 次重复查询
    ④ 选 600s 会让错误缓存跨过一次人工验证
  - 修前 `clear_scope_cache()` **全仓零调用者**（`grep -rn clear_scope_cache` 只命中定义与本次新增的 conftest）

## 2. 辖域来源（例 3）

- [x] 2.1 `resolve_org` 走 `fetch_store_ids_cached`（**不读 `state["store_ids"]`**）
  - `app/agent/nodes/resolve_org.py:83`
  - ⚠️ **B1 原文写的是「改读 `state["store_ids"]`，不再重查」，按字面实现会让 C15 失效**：
    `state["store_ids"]` 是**权限辖域**（`identity.org_paths`），
    `fetch_store_ids([hit["path_prefix"]])` 是**问句业务范围**，两份不同数据。
    两边都用 `store_ids` 则 `check_scope_overlap(store_ids, store_ids)` 恒 True，
    C15（franchisee 问长沙）不再被拒。
  - 实测确认后向 Owner 提问，选择「**保留重查，只加 TTL 缓存**」。
    实际改法是两处**共用 `fetch_store_ids_cached` 这一个入口**，
    不是两处**共用同一个值**。共用缓存 ≠ 共用答案。
  - 该判断已写进 `resolve_scope.py:65-67` 与 `resolve_org.py:75-78` 两处注释

- [x] 2.2 `conftest.py` autouse 清缓存
  - `tests/conftest.py`（38 行），fixture 在每测试**前后**各 `clear_scope_cache()` 一次
  - 触发原因：加 TTL 后出现**新的失败模式**——
    `test_fatal_error_routing.py::test_org_scope_overlapping_passes` FAIL，
    报 `biz_stores=2 my_stores=2` 却判不相交。根因是同一 prefix 的缓存跨测试泄漏：
    `test_org_scope_disjoint_sets_fatal_error` 写入 `[S00062,S00063]`，
    后者期望 `[S00045,S00062]` 却命中旧值
  - **单独跑都过，一起跑才红**——这类顺序依赖只能靠 autouse fixture 消，
    不能靠「记得手清」

## 3. 测试与反证

- [x] 3.1 5 条测试（3 + 2）
  - `tests/test_permission_consistency.py`（55 行，3 条）
    - ① `test_public_column_allowed_with_empty_set`：`column_allowed("store_name", set()) is True`
    - ② `test_sensitive_column_denied_with_empty_set`：`cost`/`cost_price` 在 `set()` 与 `None` 下均 False
    - ③ `test_sensitive_column_allowed_when_granted`：`column_allowed("cost", {"cost"}) is True`
  - `tests/test_scope_single_source.py`（155 行，2 条）
    - ④ `test_resolve_org_uses_cached_entry_not_repo_directly`：预热缓存 + `_BoomRepo` 计数，断言 `direct_calls == 0`
    - ⑤ `test_scope_cache_refetches_after_ttl`：`monkeypatch` 伪造 `time.monotonic`，
      推进 0 → 59 → 61 秒，断言查库 1 → 1 → 2 次，并断言 `SCOPE_CACHE_TTL == 60.0`
  - 输出：`5 passed in 1.91s`

- [x] 3.2 反证：回退 `column_allowed` → 2 failed
  - 回退为 `return column_sensitivity(column) in set(allowed or ())`
  - 结果 `2 failed, 1 passed`：`test_public_column_allowed_with_empty_set`、
    `test_sensitive_column_allowed_when_granted` FAIL；
    `test_sensitive_column_denied_with_empty_set` 仍 PASS（它守的是「空集合不是全放行」，
    回退后**恰好**也满足）——说明三条测试各守一件事，不是同一件查三遍
  - 已恢复

- [x] 3.3 反证：回退 `resolve_org` → `direct_calls=1` → FAIL（**首版假通过，已改**）
  - 回退为 `await dw_mysql_repository.fetch_store_ids([hit["path_prefix"]])`
  - **首版测试假通过**：`_BoomRepo.fetch_store_ids` 抛 `AssertionError`，
    被 `resolve_org` 的 `except Exception` 吞掉（只记 warning 并跳过交集检查），
    `AssertionError` 属 `Exception` 子类 → 测试 PASS
  - 修法：改 `direct_calls` 计数器，用「有没有被调用」判定，不受异常处理影响
  - 改后重跑：`AssertionError: resolve_org 不应直接调 repo.fetch_store_ids（走了 1 次）`
    / `assert 1 == 0`，日志同时泄出被吞的 WARNING
  - 已恢复

- [x] 3.4 反证：TTL 改成 `if True` → FAIL，泄出 `age=61.0s`
  - 把 `if now - stamp < SCOPE_CACHE_TTL` 改为 `if True:`
  - 结果：`AssertionError: 超过 TTL 必须重新查库，否则组织树变更永不生效` / `assert 1 == 2`
  - 日志逐字：`辖域缓存命中：paths=['/HQ/R01/'] stores=1 age=59.0s`
    / `... age=61.0s`——第二次已越过 TTL 仍命中，正是要证明的错误行为
  - 已恢复

## 4. 验收

- [x] 4.1 C18 单跑仍被拒
  - `uv run --env-file .env python eval/run_eval.py --only C18` → `[PASS]`（63.95s）
  - 日志：`WARNING execute_sql:60 - 拒绝引用不可见列：allowed=['public'] denied=['cost']`
  - 错误文案逐字不变：`该问题涉及你无权查看的字段：cost`
  - 结论：**非空集合下的行为未变**，1.1 的改动只影响空集合与已登记 public 列

- [x] 4.2 全量 244 passed
  - 修前 239，新加 5（3 + 2）= 244
  - 中途一次 239 → 244 之间出现过 `test_org_scope_overlapping_passes` FAIL，
    由 2.2 的 conftest 修掉（不是代码回退）

- [x] 4.3 全量评测 41/41（`results/20261224-143349.json`）
  - `[GATE] PASS`，总准确率 41/41 = 100%（chain 36/36、scope 5/5）
  - known_fail C13 本轮也 PASS（`42574003.24`，容差 0.01 内），不计入分子分母
  - 耗时 P50 16.8s / P90 42.8s

- [x] 4.4 性质测试三条 PASS
  - `scripts/check_properties.py` → `[check_properties] PASS`
  - 性质一 注入恒等 **41/41**
  - 性质二 辖域封闭 **93/93**（三身份合计；29/29 生效 + 12 跳过，
    跳过原因是「自带过滤⊆辖域」或「结果为空」等，逐条列出了名字）
  - 性质三 敏感列 **PASS**：area_cs 执行前拒绝 `cost`，
    且**对照 hq_admin 正常执行**（`Decimal('1331935.14')`）——
    证明断言真在查权限，不是查询恰好失败
  - ⚠️ 这三条是权限的直接守卫，1.1 改了列判断，必须确认没退化；
    性质三与 C18 从两个入口独立验证同一条性质

## 5. 文档

- [x] 5.1 `roadmap/11` 记三条
  - 实际在「待升级项」表末尾追加**两条**（表已有 44 条）：
    - `identity=None` 时指标与列两条路径方向相反
    - 「列被剔除」有三种反馈强度，用户能看到的是零种或最弱的那种
  - ⚠️ **第三处不一致（`_scope_cache` 永不过期）没有单独记一条**——
    它在本变更里被**修掉**了，而「待升级项」表的口径是
    「现在不改的理由 + 什么时候必须改」（`roadmap/11:169` 自注），
    修好的东西放进去会破坏该表语义。它的残留风险（`clear_scope_cache()`
    生产侧仍无调用点）写在 `proposal.md` 的「已知局限」里。
  - 另注：交付时口头报成「三条」是口误，实际两条。以此处为准。

## 明确未做

- 未引入 AccessPlan。判决仍分散在 `resolve_scope` / `resolve_org` /
  `filter_metric` / `inject_scope` / `execute_sql` 五处
- 未修 `identity=None` 下指标侧与列侧方向相反（会牵到 clarify 文案语义）
- 未统一三种「列被剔除」的反馈强度，`scope_notice` 帧前端仍不认
- 未在生产侧调用 `clear_scope_cache()`（TTL 兜底，60s 窗口）
- 未把 `COLUMN_SENSITIVITY` 迁进 `meta.column_info.sensitivity`（P2 的事）
