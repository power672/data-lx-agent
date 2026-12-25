# Tasks · doc-contract-restore

> 目标：回滚 `doc-baseline-sync`（12-25）里的 2 处「契约迁就实现」的降级。
> **判据：契约写「应该怎样」，不写「现在怎样」。**
> 本变更不改 `app/` 任何代码——全部价值在于把欠账重新变成「看得见的」。

## 1. 复现两处误判

- [x] 1.1 `org-scope-auth:79`：`doc-baseline-sync` 把「**应由**元数据 `meta.column_info.sensitivity` 承载」
      改成「**当前由**代码常量 `COLUMN_SENSITIVITY` 承载」→ 欠账从契约里消失
- [x] 1.2 同条副作用：`spec_verifiers.yaml` 仍算 MAPPED（指向 `test_scope_columns.py` 21 条），
      而 21 条测的正是**常量路径** → 契约说配置驱动、测试测常量，**欠账变成了「已验证」**
- [x] 1.3 `metric-governance:144`：「启用 20 / 停用 4」被改成「停用项均有 `disabled_reason`（不写条数）」
      → 方向对（写死会漂）但删过头，「启用数」这一维不再可验证

## 2. delta：org-scope-auth

- [x] 2.1 `:79` 恢复「**应由**元数据 `meta.column_info.sensitivity` 承载」
- [x] 2.2 新增正文条目「**当前实现状态：未达成**」——说明仍由 `COLUMN_SENSITIVITY` 承载、
      加敏感列需改代码并重发布、属 P2 欠账、指向 `roadmap/11`
- [x] 2.3 新增 Scenario「加敏感列不需改代码（当前未达成）」——GIVEN/WHEN/THEN/AND 四段，
      `AND` 明写「当前未达成：须改常量并重新部署（P2 迁移后本条转为已达成）」
- [x] 2.4 **额外改动（清单未提，但不改则基线自相矛盾）**：Scenario「级别的唯一来源」整条改写。
      原文是「**THEN** 从 `COLUMN_SENSITIVITY` 读取 / **AND** `meta.column_info` 当前**没有**
      `sensitivity` 列，**不得声称已由元数据承载**」——这条把实现现状写成了**契约禁令**，
      与恢复后的 `:79` 直接对立。改为「唯一来源是元数据（当前未达成，常量是现状不是契约来源）
      + 迁移期间不得另立第二份」
- [x] 2.5 **没有改 Scenario 名称**：`validate` 会拒绝「MODIFIED omits scenario(s) the current
      spec still has」（实测报错，见下）。改名=丢弃，所以一律保留原名，只改正文内容

## 3. delta：metric-governance

- [x] 3.1 第 1 条改为**相对断言**：「启用数 = 配置 `meta_config_chain.yaml` 中 `enabled: true` 的条数」，
      停用项仍须有非空 `disabled_reason`
- [x] 3.2 「**启用/停用数与配置零偏差**——多一个或少一个都算不合格」并入第 1 条。
      ⚠️ 原任务要求单列成第 2 条（共 6 条），但那样会与标题「5 条」冲突；
      且已有 Scenario「五项逐条可验」会跟着失准。故并入，条数仍为 5，
      并在 Scenario 里注明「第 1 条含两个判据」
- [x] 3.3 Scenario「启停数量不作为验收判据」正文改写：保留名称（`validate` 不许改名），
      内容由「不校验具体数量」改为「不校验**写死的数字**，改按相对断言零偏差比对」
- [x] 3.4 括号里不再写死数字（原写「2026-12-24 实测 17 / 7」），改为指向 `roadmap/11` 与配置文件

## 4. spec_verifiers.yaml 改判

- [x] 4.1 `org-scope-auth#列级：投影裁剪 [L1]`：`pytest_collects` → `no_machine_check`
- [x] 4.2 `reason` 按 `no_machine_check` 要求写全（≥20 字）：说明 21 条测的是常量路径、
      配置驱动那一半未实现、P2 迁移后可改回 `pytest_collects`
- [x] 4.3 `owner` 写 **`权限与审计负责人`**（任务原文的 `owner: owner` 是占位符；
      本文件已有 10 种 owner，该条属权限域）
- [x] 4.4 保留原 `note` 的信息（21 条覆盖了什么）并补「2026-12-25 由 pytest_collects 改判」的缘由
- [x] 4.5 `check_evidence.py --specs` 实测 **39 / 22 / 8 / 69**，BROKEN 0，PASS

## 5. roadmap/11 同步

- [x] 5.1 待升级项表「需求验证器映射」行：40/21 → **39/22**，并注明是 `doc-contract-restore` 改判 1 条
- [x] 5.2 下文「三态化已完成」段：同上
- [x] 5.3 「状态表」行的「69 条需求中 40 条有机械判据」→ **39 条**
- [x] 5.4 「敏感列清单仍是代码常量」条：升级触发条件改为「**契约已恢复为『未达成』**
      （`doc-contract-restore`，12-25）。下次改动敏感列时优先迁移 `meta.column_info.sensitivity`，
      不要继续加常量」
- [x] 5.5 **刻意不改** `:256` 与 `:292`（第二部分的「下一步」与已完成表格）。文件头约定
      「下半部分是『当时』，按阶段追加、**不改写**」；那两处属 12-24 归档时的历史快照

## 6. 反证：delta 标题改错 → archive 必须拒绝

- [x] 6.1 把 `### Requirement: 验收标准` 改成 `验收标准X`
- [x] 6.2 `openspec validate` → **仍 valid**，只多一行
      `ℹ [INFO] ... Archive would refuse this delta: metric-governance MODIFIED failed for header
      "### Requirement: 验收标准X" - not found`（退出码 0）
- [x] 6.3 `openspec archive doc-contract-restore --yes` → 打印
      `metric-governance MODIFIED failed for header "### Requirement: 验收标准X" - not found`
      + `Aborted. No files were changed.`，**退出码 1**；`openspec/specs/` 0 个改动，变更目录仍在
- [x] 6.4 恢复标题，`validate` 回到 valid 且不再有 INFO

## 7. 验收

- [x] 7.1 `openspec validate doc-contract-restore` → valid
- [x] 7.2 archive 后逐条 grep 主 spec（新文在 / 旧文不在）
- [x] 7.3 `check_evidence.py --specs` → 39 / 22 / 8 / 69
- [x] 7.4 八条探针全 PASS（探针⑥ 第 14 组同步为新数）
- [x] 7.5 `check_contracts.py --self-test` PASS
- [x] 7.6 后端 pytest 仍 248 条（未动 `app/`）

## Workflow follow-up

- [x] 变更记录在案：本批是 `doc-baseline-sync` 的**事后纠错**，两处误判原文已在 proposal 复现
- 归档由 Owner 决定（本批明令禁止 git 写操作）
