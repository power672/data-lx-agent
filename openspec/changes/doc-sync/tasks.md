# Tasks

## 1. 探针⑦

- [x] 1.1 `probe_doc_facts()`：六组数字校验，返回 (ok, count, details)
- [x] 1.2 输出序号改为 [1/7]–[7/7]，探针⑦ 置于最后
- [x] 1.3 明细行下方打印边界说明

## 2. 验收

- [x] 2.1 正常跑：七条全 OK
- [x] 2.2 阳性对照一：AGENTS.md 节点数改错 → FAIL 并指出期望/实际
- [x] 2.3 阳性对照二：README 节点数改错 → FAIL
- [x] 2.4 两处还原后 PASS
- [x] 2.5 `openspec validate doc-sync` 通过

## 完成定义

七条探针全过；两组阳性对照均触发；还原后工作区干净。