## MODIFIED Requirements

### Requirement: 扩展字段登记表 [L1]
扩展字段 SHALL 先登记后推送，未登记即推送视为违规。

未登记即推送 = 违规。新增字段必须在此登记，并说明"谁消费、前端如何降级"。

| 字段 | 类型 | 含义 | 消费者 | 前端降级 | 状态 |
|---|---|---|---|---|---|
| `scope_notice` | object | 被裁剪的列清单与原因 | 前端提示条 | 忽略该帧，不显示提示，不中断渲染 | 已登记（M1b-2） |
| `clarify` | object | 反问用户的澄清请求；对象结构 {"message": string, "dropped": string[]} | 前端澄清卡片 | 忽略该帧，退化为纯文本展示 error 或提示 | 已登记（M1b-2） |

#### Scenario: 未登记即违规
- **WHEN** 后端推送登记表中不存在的字段
- **THEN** 视为违规，需先补登记再推送

#### Scenario: 已登记字段可推送
- **WHEN** 后端推送 `scope_notice`
- **THEN** 前端按登记表的降级方式处理（显示提示或忽略），不中断渲染

#### Scenario: 澄清与错误区分
- **WHEN** 后端需要反问而非报错（如请求的指标全部不可见）
- **THEN** 推 `clarify` 帧而非 `error` 帧
