# Proposal

## 说明

本变更的代码与测试**先于档案落地**（2026-12-24）。此处补建档案，目的是可追溯，不是重新走流程。

因此本文档与前几个变更的写法**不同**：不是「打算做什么」，而是「已经做了什么、
为什么这么做、哪些地方当时判断错了」。所有数字都是实测值，不是预估。
凡是事后才发现的问题，都在对应位置直说，不做美化。

## Why

权限判决有三处不一致，其中两处是真缺陷。它们不是理论问题：

- `column_allowed('store_name', set())` 返回 False，而模块 docstring 写
  「未登记的列一律视为 public」——docstring 与代码相反。
  `auth.py:105` 的注释担心的「空集合让所有列不可见（含 public）」正是现状。
- `_scope_cache` 永不过期，`clear_scope_cache()` 全仓零调用者
  → 组织树变更后旧 store_ids 一直用，新开门店永远不被注入。

把这两条修掉，是为了在引入 AccessPlan 结构之前，
不把已知的错固化成结构的一部分。

第三处（`identity=None` 时指标侧与列侧放行方向相反）本轮**未修**，
只记入 `roadmap/11` 待升级项——它的可观测路径目前被 `resolve_scope` 的
`fatal_error` 兜住，改动会牵到 clarify 的文案语义，不适合夹带。

## What Changes

按实际落地写（不是计划）：

- `scope_columns.column_allowed` 重写：public 恒放行；类型放宽到 `Iterable`
  - 判据从「敏感级别 ∈ 允许集合」改为「public 恒放行，其余按级别求交」
  - `set(allowed or ())` 在这一个函数里收口，消除原先散在 5 处的 `or []`
  - 非空集合下行为**完全不变**：`{"public"}` 下 `cost` 仍被拒（C18 依赖），
    `{"*"}` 下 `cost` 仍被拒（通配已移除，不等同放行）
- `_scope_cache` 加 60s TTL，缓存条目改 `(store_ids, expires_at)`
  - key 同时从 `(role, paths)` 简化为 `(paths,)`：`role` 不进 SQL，
    按 role 各存一份纯属浪费（只用于日志）
  - `SCOPE_CACHE_TTL = 60.0` 写进模块常量，上方附 4 条依据注释
    （正确性兜底而非性能优化 / 维度表变更方式是跑迁移脚本 /
    不缓存会让评测一轮 82 次重复查询 / 600s 会让错误缓存跨过一次人工验证）
- `resolve_org` 改走 `fetch_store_ids_cached` 同一入口
  - ⚠️ **不改为读 `state["store_ids"]`** —— 那是另一个问题
    （权限辖域 vs 问句业务范围），合并会让 C15 退化成恒放行。
    该判断已写进 `resolve_scope.py` 的注释。
  - 两个 prefix 不同仍会各查一次库，那两次**本来就该是两次**；
    共用入口消除的是「同一 prefix 在同一次查询里拿到两份结果」的窗口。
- 新增 `tests/conftest.py`：autouse 每测试前后清缓存
  - 缓存跨测试泄漏：`test_org_scope_disjoint_sets_fatal_error` 与
    `test_org_scope_overlapping_passes` 用同一 prefix 配不同假仓储，
    前者写入 `[S00062,S00063]`，后者期望 `[S00045,S00062]` 却命中旧值
  - **单独跑都过，一起跑才红**——这是加缓存后才会出现的新失败模式
- 新增 `test_permission_consistency.py`（3 条）+ `test_scope_single_source.py`（2 条）
- 同步更新 `test_scope_columns.py` 的 2 条既有测试
  - `test_empty_allowed_denies_sensitive` → `test_empty_allowed_still_allows_public`
  - `test_star_no_longer_wildcards` 里 public 列的断言从 False 改为 True
  - ⚠️ 这两条**原先把 bug 钉成了规格**。本可以只改代码让它们红，
    选择同时更新并在 docstring 写明理由——因为旧断言与模块 docstring、
    `auth.py:105` 注释三处互相矛盾，问题在规格本身

## 一个反证教训（必须写）

第 ④ 条测试最初是假通过：`_BoomRepo.fetch_store_ids` 抛 `AssertionError`，
被 `resolve_org` 的 `except Exception` 吞掉，测试照样 PASS。

日志里能清楚看到它被吞的那一刻：

```
WARNING | resolve_org:88 - 问询组织门店解析失败，跳过交集检查：org=长沙 err=若被直接调用，这里会抛
INFO    | resolve_org:107 - 识别组织范围：长沙（city，level 4，prefix /HQ/R03/R03-P07/R03-P07-长沙/）
```

改用 `direct_calls` 计数器后才是真红（`assert 1 == 0`）。

—— 用「抛异常」守调用次数不可靠，凡是有 `except` 的地方都会被吃掉。
更一般的教训：**只见过绿灯的检查不可信**。反证不是为了走流程，
它是唯一能区分「断言在守规矩」和「断言守着一件永远成立的事」的手段。

## What Does Not Change

- **C18 行为**：`area_cs` 的 `visible_cols=['public']` 看 `cost` 仍被拒，
  错误文案逐字不变（`该问题涉及你无权查看的字段：cost`）
- **C15 行为**：`franchisee` 问长沙仍被拒（`scope_disjoint`）
- **`identity=None` 的语义**：两处仍不一致，本轮不动（见 Why 末段）
- **三种「列被剔除」反馈强度**：仍并存，只记入 roadmap/11
- **`COLUMN_SENSITIVITY` 硬编码位置**：仍在 `scope_columns.py`，未迁进
  `meta.column_info.sensitivity`（P2 的事）

## Risks

1. **加缓存 = 加一致性窗口**。修之前缓存永不过期（错误方向是「永久旧」），
   修之后最长 60s 旧。若有人把 TTL 调大到小时级，等于回到原状——
   所以写在常量上方的是依据，不是建议值。
2. **`column_allowed` 是安全开关**。public 恒放行扩大了放行面（仅限未登记列）。
   缓解：`COLUMN_SENSITIVITY` 只登记 `cost` / `cost_price` 两项，
   且新增敏感列必须在册——否则会被默认当 public 放行。
   这条本来就存在（`column_sensitivity` 的默认值），本次没有加重。
3. **更新既有测试断言会掩盖真回归**。缓解：只改与 public 相关的两条，
   `cost` 相关断言一条未动；C18 单跑 + 性质三独立验证同一条性质。
4. **补记档案永远有事后合理化风险**。缓解：所有数字来自实测输出，
   失败与返工（第 ④ 条假通过、B1 原方案被否）都写进正文，不删。

## 已知局限

- 本变更**没有**引入 AccessPlan，只是把两处已知错误修掉。
  「判决分散在五处」这个结构性问题原样保留（见 `roadmap/11` 待升级项「权限判决」）。
- `clear_scope_cache()` 在生产侧仍无调用点。TTL 是兜底，不是替代——
  迁移脚本跑完后**应当**显式调用它，否则最长 60s 内仍用旧数据。
