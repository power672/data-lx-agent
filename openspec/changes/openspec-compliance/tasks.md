# 任务：基线改写

## T1 · 小文件批（3 份）

语义槽解析 / 组织权限 / 检索契约

每份：Purpose + Requirements + SHALL + Scenario；记录表格行数前后对比

验收：validate --specs 对这三份无 ERROR

## T2 · 中文件批（3 份）

查询 API / 会话存储 / SQL 安全

验收同上

## T3 · 大文件批（3 份）

指标治理 / SSE 协议 / 评测契约

验收同上

## T4 · 端到端验证

建临时变更，用 openspec archive 合并，确认成功且表格无损，然后还原

验收：archive 输出 `Specs updated successfully`

## 完成定义

9 份 validate 全绿；每份 requirements > 0；表格行数全部相等；archive 可用。

> 所有新增的 SHALL 陈述与 Scenario 必须能在改写前的原文中找到依据；
> 无法溯源的视为新增语义，需单独评审或删除。
