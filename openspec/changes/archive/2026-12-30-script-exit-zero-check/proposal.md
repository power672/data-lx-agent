# `check_evidence` 新增 `script_exit_zero` 判据类型

## Why

`roadmap/11` 有一条待升级项（原 `:210`，现 `:214`）：

> `check_evidence` 缺 `script_exit_zero` 判据，好判据只能记成「无机器验证」

它的升级触发条件写的是「**出现第二条「有独立脚本、判据是退出码」的需求时**」。
该条件**已满足**，现在有两条：

1. **`semantic-slots#节点契约一致`** → `app/scripts/check_graph_manifest.py`
   （判据 = 脚本跑完退出码 0，实测 PASS：manifest 18 / add_node 18 / 缺失 [] / 多余 []）
   —— 现在记 `no_machine_check`（**口径失真**：判据早就有，只是类型不支持）；
2. **`conversation-storage#前端契约`** → frontend 的 vitest
   （`npm run test` → 4 passed，exit 0）—— 现在 **UNMAPPED**
   （2026-12-24 已有 vitest 框架，但 `check_evidence.py` 没有任何一种类型能跑它）。

`data-lx-agent/scripts/check_evidence.py` 的 `CHECK_TYPES` 原有 6 种：
`sql` / `file_exists` / `file_contains` / `pytest_collects` / `manual` /
`no_machine_check` —— **没有一种能表达「运行某命令并断言退出码 0」**：

| 类型 | 为什么不行 |
|---|---|
| `sql` | 只查数据库，与脚本退出码无关 |
| `file_exists` | 只能看「文件在不在」，不能跑它 |
| `file_contains` | 只能看字面，**无法表达集合相等 / 运行结果**；查 `"add_node("` 在删掉一个 `add_node` 时照样绿（假绿灯） |
| `pytest_collects` | 只 `--collect-only`，**不执行**测试/脚本 |
| `manual` | 「有归属、无判据」，比 `no_machine_check` 还弱 |
| `no_machine_check` | 显式声明「没有机械判据」，而这里判据是有的 |

## What Changes

### 一、`check_evidence.py` 新增 check 类型 `script_exit_zero`

- `CHECK_TYPES` 加 `"script_exit_zero"`
- 新增 `eval_script_exit_zero(check)` 并挂进 `EVALUATORS`
- YAML 配置字段（`openspec/spec_verifiers.yaml`）：

```yaml
check: script_exit_zero
cmd: [uv, run, python, app/scripts/check_graph_manifest.py]  # 必填：非空 list[str]
cwd: data-lx-agent                                             # 可选：相对仓库根
timeout_s: 120                                                 # 可选：默认 120
note: ...   # 可选（照旧）
owner: ...  # 可选（照旧）
```

语义：

| 情况 | 结果 |
|---|---|
| `exit 0` | PASS（MAPPED），detail=`exit 0: <cmd>` |
| `exit != 0` | BROKEN，detail 含 **exit code + 输出尾部**（截断至 400 字） |
| 超时（`TimeoutExpired`） | BROKEN，detail 含 `>Ns` + 已产出的输出尾部 |
| 找不到命令（`shutil.which` / 路径不存在） | BROKEN，detail=`找不到命令: <cmd[0]>` |
| `cmd` 不是非空 `list[str]` / `cwd` 不存在 / `timeout_s` 非法 | BROKEN（配置错不静默放过） |

⚠️ **不用 `shell=True`**、不做字符串拼接（引号/路径空格/中文原样传递，跨平台一致）；
⚠️ 沿用判据 15：`encoding="utf-8", errors="replace"` + `PYTHONIOENCODING=utf-8`（两端都要设）。

### 二、拿 `semantic-slots#节点契约一致` 试刀

`openspec/spec_verifiers.yaml`：

- 该条从 `no_machine_check`（+ 长 `reason`）改成 `script_exit_zero` +
  `cmd: [uv, run, python, app/scripts/check_graph_manifest.py]` + `cwd: data-lx-agent` + `note`
- 上方 `:910-918` 段注释同步（「现状 2 MAPPED + 1 no_machine_check」→「3 条 MAPPED」）
- 三态 **53/24/1/78 → 54/23/1/78**（`no_machine_check` 减 1，MAPPED 加 1）

### 三、顺手改一处旧口径

`roadmap/11` 里「前端契约要建前端测试框架（1 天）」是 `frontend-sse-test`（12-24 后？实为 12-24 时还没有 vitest）之前的旧话，
2026-12-30 核实实情已不同：

> **框架已有**（`vitest ^5.1.2`，`npm run test` → `4 passed`，`src/sse.test.ts` 4 条），
> **缺的是** ① jsdom 环境（现 `environment: 'node'`，无 jsdom / @testing-library）
> ② Scenario（abort 顺序 / `dwx_thread_id` 恢复）的行为测试
> ③ 判据类型 —— `script_exit_zero`（本变更落定）。

同步改 `roadmap/11:191`（B 档行）与 `roadmap/11:214`（待升级项标 ✅ 已修复）。

## What Does Not Change

- **不改前端**（不动 `frontend/` 任何文件）
- 不改任何业务代码（只动 `scripts/check_evidence.py` 与文档/测试）
- 无 delta（`skip_specs: true`），不改基线
- 不归档、不动归档数 81 与「最近三条」
- `conversation-storage#前端契约` 仍 UNMAPPED（留给下一次前端测试变更）

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | `pytest tests/test_check_evidence_script_exit_zero.py -q` | **15 passed** |
| 2 | 真命令 `semantic-slots#节点契约一致` → `eval_script_exit_zero` | `(True, "exit 0: uv run python …")` |
| 3 | 反证：写入 exit 1 命令 → `check_evidence --specs` | 1 条 BROKEN，detail 含 `退出码 1` + `输出尾部`，exit code 1 |
| 4 | `check_evidence --specs` | **54 / 23 / 1 / 78**，BROKEN 0，PASS |
| 5 | `pytest -q` 全量 | 415 → **430 passed** |
| 6 | 八条探针 + `--self-test` | 全 PASS |
| 7 | `openspec validate script-exit-zero-check --strict` | valid（INFO skip_specs） |
