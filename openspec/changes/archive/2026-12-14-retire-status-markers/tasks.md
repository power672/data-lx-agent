# Tasks

## 1. delta 修正（4 处）

- [ ] 1.1 `conversation-storage`：RENAMED 归属契约标题，去掉 `（status: 待实现 M1）`
- [ ] 1.2 `retrieval-contract`：RENAMED 三路缺一不可标题，去掉 `（status: 已实现 2026-12-10）`
- [ ] 1.3 `query-api`：MODIFIED 请求体契约，删表格里 `[status: 待实现（M1）]`
- [ ] 1.4 `sql-security`：MODIFIED 四道防线，删表格里 `[status: 待实现（M1）]`

## 2. 手改前言（3 处，delta 够不到）

- [ ] 2.1 `org-scope-auth:4` 状态行改为指向 `roadmap/11`
- [ ] 2.2 `metric-governance:4` 状态行改为陈述事实 + 指向 `roadmap/11`
- [ ] 2.3 `semantic-slots:5` 删掉其中的 status 片段

## 3. 校验

- [ ] 3.1 `grep 'status:' openspec/specs/*/spec.md` → 0 处
- [ ] 3.2 `openspec validate retire-status-markers` → valid，无 INFO
- [ ] 3.3 `openspec validate --specs` → 9 passed
- [ ] 3.4 探针六条 + 自检 → 全 PASS
- [ ] 3.5 探针③ 的 10 条映射仍全部命中

## 4. 归档

- [ ] 4.1 `openspec archive retire-status-markers`（期望 +0 / ~2 / -0 / →2）
