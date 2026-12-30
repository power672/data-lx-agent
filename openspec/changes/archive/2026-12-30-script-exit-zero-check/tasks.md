# 任务清单

## 一、给 `check_evidence.py` 加 `script_exit_zero`

- [x] `CHECK_TYPES` 加 `"script_exit_zero"`（`data-lx-agent/scripts/check_evidence.py`）
- [x] `DEFAULT_SCRIPT_TIMEOUT_S = 120`、`SCRIPT_OUTPUT_TAIL_MAX = 400` 两个常量
- [x] 新增 `eval_script_exit_zero(check)`：
      - `cmd` 校验：非空 `list[str]`（拒 str / 空 list / 非 str 元素）
      - `cwd` 可选：`_resolve` 后 `is_dir()`，否则 BROKEN
      - `timeout_s` 可选：正整数（排除 bool），默认 120
      - 命令可解析性：`Path(cmd[0]).is_file() or shutil.which(cmd[0])`，否则 BROKEN
      - `subprocess.run(cmd, cwd=..., capture_output=True, text=True,
        encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING":"utf-8"},
        timeout=timeout_s)` —— 不用 `shell=True`
      - exit 0 → PASS；exit≠0 / `TimeoutExpired` / `OSError` → BROKEN（带 exit code 或 `>Ns` + 输出尾部截断）
- [x] 新增 `_output_tail(out)`：保留**末尾**、压成一行、超 400 字截断加 `…`
- [x] `EVALUATORS` 加 `"script_exit_zero": eval_script_exit_zero`

## 二、单测 `tests/test_check_evidence_script_exit_zero.py`（15 条）

- [x] importlib + fixture `ce`（照 `test_check_evidence_pytest_collects.py` 的做法）
- [x] 通过路径 3 条：exit 0（消息带命令）/ stdout+stderr 不影响 exit 0 / `cwd` 相对仓库根
- [x] 失败路径 2 条：exit 3（含 exit code 与输出尾部）/ 超长输出截断保留末尾
- [x] 超时 2 条：`timeout_s: 1` 睡 10s → 超时消息 / `timeout_s` 非法值（"60"、1.5、True、0、-5、[1]）
- [x] 配置非法 6 条：cmd 非非空 list[str]（str / [] / None / ["python",1] / ["","x"] / 123 / dict）/
      不填 cmd / cwd 不存在 / cwd 非字符串 / 找不到命令 / 绝对路径命令
- [x] 接线 2 条：注册进 CHECK_TYPES + EVALUATORS / `--specs` 归 MAPPED 不归 no_machine_check

## 三、`openspec/spec_verifiers.yaml` 试刀

- [x] `semantic-slots#节点契约一致` 由 `no_machine_check` + reason 改成
      `check: script_exit_zero` + `cmd: [uv, run, python, app/scripts/check_graph_manifest.py]`
      + `cwd: data-lx-agent` + `note`（实测输出 / 沿革 / 执行时机 / 别把探针⑥ 当它）+ `owner: 图编排负责人`
- [x] 上方 `:910-918` 段注释改写成「现 3 条 MAPPED」

## 四、反证（贴输出）

- [x] 临时把 `cmd` 改成 `[uv, run, python, -c, "import sys; print('INJECTED-FAIL'); sys.exit(1)"]`
      → `check_evidence --specs` 报 1 条 BROKEN：`脚本退出码 1: …；输出尾部: INJECTED-FAIL`，exit code 1
- [x] 恢复原 yaml → 54/23/1/78 PASS

## 五、文档同步

- [x] `roadmap/11` 三态副本 3 处（`:135` 整行 4 数 → 54/23/1、引用块 `MAPPED **54** /` 与
      `` `no_machine_check` **23** ``）
- [x] `roadmap/11:135` 叙述（新增 `script-exit-zero-check` 一句；54 条有机械判据 / 23 条有 owner）
- [x] `roadmap/11` 引用块补 `script-exit-zero-check` 说明 + 改写「节点契约一致」旧说明
- [x] `roadmap/11:191` B 档行：`#节点契约一致` 标 MAPPED；`#前端契约` 旧口径「要建前端测试框架（1 天）」
      → 实情（框架已有 / 缺 jsdom + Scenario 行为测试 + 判据类型）；「先做工具侧」标已完成
- [x] `roadmap/11:214` 待升级项标 ✅ 已修复 + 修复说明
- [x] `AGENTS.md:76` 415 → **430**
- [x] `TEMP-work-plan.md`：T1 的节点契约一致现状、前端契约旧估时、本变更记录

## 六、验收

- [x] `pytest tests/test_check_evidence_script_exit_zero.py -q` → **15 passed**
- [x] `pytest tests/ -q` → **430 passed**
- [x] `check_evidence --specs` → **54 / 23 / 1 / 78**，BROKEN 0，PASS
- [x] `check_contracts.py` 八条 → 全 PASS（三态副本 3 处一致、14 组数字一致）
- [x] `check_contracts.py --self-test` → PASS
- [x] `openspec validate script-exit-zero-check --strict` → valid
