# Tasks

## 1. 删除 changelog

- [x] 1.1 删除 6 份 `openspec/specs/<cap>/changelog.md`

## 2. 删除探针④

- [x] 2.1 删除 `probe_merge_trace()` 及其调用块
- [x] 2.2 探针序号前移：⑤→④（tasks）、⑥→⑤（proposal）、⑦→⑥（文档数字）
- [x] 2.3 docstring 的探针清单同步
- [x] 2.4 探针⑥ 里「探针条数」的真值来源随函数减少自动变 6

## 3. 更新文档

- [x] 3.1 `07` §13 规则第 4 条：删去 changelog 兜底说明；探针清单改六条并重编号
- [x] 3.2 `07` §13 的「七条探针分别是」改为六条、重编号
- [x] 3.3 `AGENTS.md` 探针条数 七 → 六（两处）
- [x] 3.4 `12-OpenSpec对齐评估`：§6 决策第 3 条与 §8 末尾，追加「该机制已于 2026-12-11 退役」
- [x] 3.5 `14-文档同步对照` 若有提及则同步

## 4. 验收

- [x] 4.1 探针六条全 PASS，序号连续
- [x] 4.2 grep 无残留
- [x] 4.3 `openspec validate --specs` 9 passed
- [x] 4.4 `openspec validate retire-changelog` 通过