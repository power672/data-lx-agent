# Proposal

## Why

`AGENTS.md`、`README.md`、`roadmap/*` 不在 OpenSpec 校验范围内，没有任何探针守护，
长期滞后于代码：2026-12-11 实测 README 仍写「13 节点 / v1 26 条」，而实际是 15 节点 / 13 条护栏。
文档分级与同步对照表已于同日建立（`roadmap/14`），但**仍靠人对着表检查**。
本变更把文档中的**关键数字**纳入机器校验，把「靠人」收窄到「只有文字描述靠人」。

## What Changes

### 探针⑦：文档数字一致性

在 `scripts/check_contracts.py` 增加 `probe_doc_facts()`，校验六组「文档说法 vs 真值」：

| 文档 | 说法 | 真值来源 |
|---|---|---|
| AGENTS.md | `N 个节点` | `app/agent/graph.py` 的 `add_node` 计数 |
| AGENTS.md | `N 条护栏` | `eval/cases_chain.yaml` 的 `- id:` 计数 |
| AGENTS.md | `N 份基线` | `openspec/specs/` 子目录数 |
| AGENTS.md | `N 个变更` | `openspec/changes/archive/` 子目录数 |
| README.md | `LangGraph（N 节点）` | 同上 add_node |
| README.md | `N 条护栏用例` | 同上用例数 |

输出格式改为 `[1/7]`–`[7/7]`，探针⑦ 排在最后。
明细行下方打印边界说明：

（仅校验上述六组数字；文档的文字描述不在校验范围，仍靠人工）

## What Does Not Change

- 不改任何产品代码
- 不改基线
- **不校验文档的文字描述**——「超市」改「零食连锁」这类改动探针看不见

## Acceptance

| # | 检查 | 期望 |
|---|---|---|
| 1 | 正常跑 | 七条全 OK，exit 0 |
| 2 | 阳性对照：把 AGENTS.md 的「15 个节点」改成「14 个节点」 | 探针⑦ FAIL，指出期望 15、实际 14 |
| 3 | 还原 | PASS |
| 4 | 阳性对照：把 README 的「LangGraph（15 节点）」改成 16 | 探针⑦ FAIL |
| 5 | 还原 | PASS |
| 6 | `openspec validate doc-sync` | 通过 |

## Risks

| 风险 | 对冲 |
|---|---|
| 数字每次变更都要同步改文档 | 这正是目的——机械强制 Tier-1 同步 |
| 正则匹配过严导致误报 | 只匹配固定句式；句式改了需同步改探针，已在 14 号文档写明 |
| 让人误以为文档已被完全守护 | 明细行固定打印边界说明，不夸大覆盖 |