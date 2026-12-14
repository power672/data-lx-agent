# 验收结论：housekeeping

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-14 |
| 范围 | 文档审计发现的 3 处问题 + 第 14 条判据 |
| 记录方式 | 实施后补写（见 proposal 的「流程说明」） |

## 逐条核验

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | `tools.py --help` 子命令数 | 8 | 8（claim / migrate / evidence / doctor / meta / contracts / token / smoke） |
| 2 | 各子命令 `--help` 退出码 | 0 | 全部 0（含 async 的 `meta`） |
| 3 | 未登记脚本能否被测试抓到 | FAIL 并点名 | 注入 `scripts/_zz_unregistered_tmp.py`（含 `def main(`）→ `AssertionError: ... _zz_unregistered_tmp`，FAIL |
| 4 | 注释数字写错能否被抓 | FAIL，exit 1 | AGENTS.md 改 999 → 「AGENTS.md 单测条数 期望 102 实际 999」，`real_exit=1`；改回 102 → `OK（11 组数字与真值一致）`，exit 0 |
| 5 | pytest | 102 | 102 passed, 1 warning in 13.02s |
| 6 | 探针七条 + 自检 | PASS | 七条全 OK；自检 5 条 OK + 覆盖率 4/3/0，`SELF-TEST PASS` |

## 关键证据

- 探针⑥ 扩到 11 组后，「单测条数」首次受护；此数一年内漂了 3 次（14→94→102）
- `test_all_scripts_registered` 的判据是 **文本含 `def main(`**（不是 `__main__` 入口）。
  这么定是因为 `check_meta_yaml` 有 `async def main()`，而 `tools.py` 自身也有
  `def main(` 需按文件名排除，两者都不是「有 `__main__` 块」能一并覆盖的
- `roadmap/README.md` 的「实际」列被删除而非加守护：
  该列的信息在 `roadmap/11` 与探针⑥ 覆盖的 `§二` 标题里已有副本，删它不丢信息
- 探针⑥ 新增 pytest 收集，实测 `_count_tests` 4.53s、整条探针⑥ 4.62s；
  对比扩组前约 0.1s，代价主要在这

## 已知限制

- `L0_MAP` 的值仍是自由文本，探针只验键是否登记。结构性修法属 `spec-traceability`
  （把「需求 → 验证器」做成可执行的映射表，而非人写的说明列）
- 「评测 18 条」尚未纳入探针⑥：需读 `eval/cases_chain.yaml` 并解析 YAML，
  与本轮「只做文档与探针一致性」的范围不符，留待后续
- `tools.py` 的 `SUBCOMMANDS` 仍需手工登记。测试只能保证「登记了的不缺」与
  「脚本都有了登记」，不能保证说明文字准确——那仍是自由文本

## 结论

通过。三处问题全部修复，且各自新增了防止复发的机制：
① 加注释 + 探针⑥ 扩组、② 删列、③ 加 `test_all_scripts_registered`。
