# 语义槽解析 · 增量契约

> 版本 2026-12（原 delta 来自 archive/semantic-slots，2026-12-10 补并入基线）

> 落地 C5（path 前缀）与 C6（时间键）。status: 待实现（apply 阶段）。

## ADDED Requirement: 组织范围解析

问句含组织名（大区/省区/城市）时，生成 SQL 前必须解析为路径前缀。

### Scenario: 大区
- Given 含"华东" / When resolve_org / Then path_prefix="/HQ/R01/"，level=2

### Scenario: 省区
- Given 含"湖南" / When resolve_org / Then path_prefix="/HQ/R03/R03-P07/"，level=3

### Scenario: 城市
- Given 含"长沙" / When resolve_org / Then path_prefix 以 "/R03-P07-长沙/" 结尾，level=4

### Scenario: 组织优先于门店
- Given "长沙"既是城市节点也出现在门店名中 / When resolve_org / Then 取 level=4 城市节点，并记日志

### Scenario: 未识别
- Given 不含组织名 / When resolve_org / Then 不写 org_scope，上下文与变更前一致

## ADDED Requirement: 相对时间解析

### Scenario: 上周
- Given as_of=20261209 / When 含"上周" / Then week, "2026-W49", 20261130, 20261206

### Scenario: 本月
- Given as_of=20261209 / When 含"本月" / Then "2026-12", 20261201, 20261209

### Scenario: 年初至今
- Given as_of=20261209 / When 含"今年"或"年初至今" / Then 2026, 20260101, 20261209

### Scenario: 未识别
- Given 不含时间词 / When resolve_time / Then 不写 time_range，行为与变更前一致

## ADDED Requirement: 节点契约一致

### Scenario: manifest 与实现一致
- Given manifest 声明 15 节点 / When 校验脚本 / Then 与 add_node 名称集合一致，否则退出码 1
