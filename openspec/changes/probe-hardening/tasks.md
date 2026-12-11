# Tasks

## 1. --self-test

- [ ] 1.1 探针函数支持注入根路径（默认真实路径，自检传临时目录）
- [ ] 1.2 四条文件类探针各备两份夹具：合规期望 PASS、违规期望 FAIL
- [ ] 1.3 新增 --self-test 入口，逐条断言并汇总，任一不成立 exit 1
- [ ] 1.4 输出格式：[self-test] ③ L0 条款映射  合规=PASS 违规=FAIL  OK

## 2. 探针⑥ 补齐

- [ ] 2.1 新增三组：roadmap/README 的归档变更数、节点数、护栏数
- [ ] 2.2 正则精确到表格行，避免多处命中
- [ ] 2.3 明细文案改为「10 组数字」

## 3. 文档

- [ ] 3.1 roadmap/13 记明 ①② 不做自检的边界与原因
- [ ] 3.2 roadmap/07 §13 归档流程加一步：归档前跑 --self-test
- [ ] 3.3 AGENTS.md 验证命令加一行 --self-test

## 4. 验收

- [ ] 4.1 自检四条全 OK
- [ ] 4.2 破坏探针③ 正则 → 自检 FAIL 并指出
- [ ] 4.3 还原 → 自检全 OK
- [ ] 4.4 正常跑十组全 OK
- [ ] 4.5 roadmap/README 节点数改错 → 探针⑥ FAIL
- [ ] 4.6 openspec validate probe-hardening 通过