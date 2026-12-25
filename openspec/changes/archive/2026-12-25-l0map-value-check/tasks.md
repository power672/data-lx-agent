# Tasks · l0map-value-check

## 1. 核实现状（先做）

- [x] 1.1 读 `probe_l0` 实现（`check_contracts.py:417-438`）：确认它只做
      「键是否登记」的匹配，返回 `(bool, int, list[str])`
- [x] 1.2 读 `L0_MAP`（`:42-54`）：11 条，其中数字类声明 5 处
      （`test_auth(7)` / `test_owner_scope(14)` / `test_route_auth(3)` /
      `test_silent_termination(3)` / `13 条护栏`）
- [x] 1.3 实测四个测试文件的函数数，确认前四个数字都对，只有「13 条护栏」过期
      → `test_auth` 7 / `test_owner_scope` 14 / `test_route_auth` 3 /
      `test_silent_termination` 3
- [x] 1.4 确认 `_count_eval_cases(root)` 已存在（`:590`），直接复用它数护栏用例

## 2. 改 `probe_l0`（检查 A + 检查 B）

- [x] 2.1 加 `_check_l0_value_declarations(root)` 辅助函数，返回问题列表：
  - 检查 A：`test_([a-z_0-9]+)\((\d+)\)` → 定位 `tests/test_<name>.py`
    → 数 `^(async )?def test_` → `N != M` 或文件不存在即报
  - 检查 B：`(\d+)\s*条护栏` → 与 `_count_eval_cases(root)` 比
  - 扩展位：`eval (\d+) 条`（当前无命中，留位）
- [x] 2.2 在 `probe_l0` 末尾把这两类问题并入 `unregistered`（**返回签名不变**）
- [x] 2.3 注释写清「为什么不查反向」——`L0_MAP` 的定义域是「L0 条款」不是
      「测试文件」
- [x] 2.4 注释写清「与探针⑧ 的分工」——③ 管这个位置的值对不对，
      ⑧ 管那个错串有没有在别处复现

## 3. 修 `L0_MAP:48`

- [x] 3.1 `"13 条护栏 + 越权 C14/C16 + 注入后 EXPLAIN"`
      → `"42 条护栏 + 越权 C14/C16 + 注入后 EXPLAIN"`

## 4. `--self-test` 的 ③ 段加三条样例

- [x] 4.1 **合规样例**：夹具里造 `tests/test_auth.py`（7 个 `def test_`）+
      `eval/cases_chain.yaml`（42 个 `- id:`），value 写 `test_auth(7)`
      与 `42 条护栏` → 必须 PASS
- [x] 4.2 **违规样例 A**：同夹具，value 写 `test_auth(8)` → 必须 FAIL
- [x] 4.3 **违规样例 B**：同夹具，value 写 `13 条护栏` → 必须 FAIL
- [x] 4.4 **违规样例 C**：value 写 `test_nonexist(3)` → 必须 FAIL（文件不存在）
- [x] 4.5 ⚠️ **桩必须自造**：不能依赖真实仓库（真仓库一变自检就漂）。
      但要注意——合规样例必须让**真实 `L0_MAP` 里所有数字类声明都能落地**，
      否则真表里的 `test_owner_scope(14)` 等会因夹具里没有对应文件而误 FAIL。
      处理：夹具按真实 `L0_MAP` 的声明值反向构造桩文件（造
      `test_auth.py` 7 个函数、`test_owner_scope.py` 14 个……），
      或给 `probe_l0` 加可注入的 `l0_map` 参数。**选后者**——夹具只声明它想测的东西。

## 5. 验收

- [x] 5.1 八条探针全 PASS（探针③ 现在同时校验键与两类值）
- [x] 5.2 **反证 1**：`test_auth(7)` → `test_auth(8)` → ③ 必须 FAIL 且报
      「声明 8，实际 7」；改回
- [x] 5.3 **反证 2**：`:48` 改回「13 条护栏」→ ③ 必须 FAIL 且报
      「声明 13 条护栏，实际 42 条」；改回
- [x] 5.4 **反证 3**：某条 value 的 `test_xxx(3)` → `test_nonexist(3)`
      → 必须 FAIL 且报「文件不存在」；改回
- [x] 5.5 `--self-test` PASS（含新增 3 条样例）
- [x] 5.6 `pytest --collect-only` 仍 248（未动 app/）
- [x] 5.7 `git status --short`（只读）

## 留给 Owner 的决定（不是待办）

- **检查 A 用「数函数个数」而非「跑 pytest 收集数」**：`_count_tests` 用的是
  `--collect-only`（因为 parametrize 会展开），但这里必须数函数——
  `L0_MAP` 写的是 `test_auth(7)` 这种「函数条数」口径，与 collect 数不是一回事。
  若改用 collect 数，parametrize 展开后会与声明值对不上，反而制造假报警。
  **两个口径都对，但对应不同的问题，不要统一。**
- **「eval 13 条复算」（漂移 ②）本变更不管**：它已过期两次，但现在表里
  那行写的是「eval 口径类用例复算 + 三轮对照」——**已不含数字**（在
  `doc-baseline-sync` 那批改掉了）。所以这类问题已被「不写数字」治本，
  只剩 `N 条护栏` 这一处还写死数。
