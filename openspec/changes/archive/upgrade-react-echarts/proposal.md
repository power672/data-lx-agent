# Proposal: 升级三 · React + Echarts 前端重构

## Why

当前前端是单文件 `test_client.html`（原生 JS + 内联 CSS），虽能跑通联调，但存在明显局限：无组件化、无图表可视化、多轮对话仅靠折叠区堆叠。需要升级为正式的 React 应用，并用 Echarts 把查询结果可视化，提升产品成熟度。

## What

用 React 18 + Vite 重构前端，引入 Echarts 图表，保留 SSE 流式与多轮对话能力。

## 技术栈锁定

| 组件 | 选型 | 说明 |
|---|---|---|
| 框架 | React 18 | 组件化 UI |
| 构建 | Vite | 快速开发与打包 |
| 图表 | Echarts 5 | 结果可视化 |
| SSE 客户端 | 原生 fetch + ReadableStream | 复用已验证的解析逻辑 |
| 状态管理 | React useState / useReducer | 轻量，无需 Redux |
| 样式 | CSS Modules 或 Tailwind | 待定 |

## 组件拆分（详见 specs/react-components.md）

```
App
├─ ChatInput          # 输入框 + 发送按钮
├─ ProgressSteps      # 执行进度（stage 步骤列表）
├─ SqlPanel           # 折叠的 SQL 展示（含复制）
├─ ResultPanel        # 结果展示容器
│   ├─ ResultChart    # Echarts 图表（新增）
│   └─ ResultTable    # 结果表格
└─ MessageList        # 多轮对话消息列表（新增）
```

## Echarts 图表数据映射（详见 specs/chart-mapping.md）

`result: list[dict]` 自动分析 → 选择合适的图表类型：

| 结果形态 | 判定 | 渲染 |
|---|---|---|
| 空数组 | 无结果 | 空状态 |
| 单行单列（数值） | `[{total: 1998.0}]` | 大数字卡片 |
| 1 维度 + 1 度量 | `[{region_name, total}, ...]` | 柱状图 / 饼图 |
| 多列 / 非数值 | 复杂结果 | 表格 |

## 改动范围

- **新增**：`frontend/` 目录（Vite + React 项目），保留 `test_client.html` 作为极简备份。
- **后端不变**：SSE 协议、Query API 契约不变（遵循 `openspec/specs/` 基线）。

## 约束

- **契约不变**：前端严格遵守 SSE 四字段（stage/sql/result/error）与 QuerySchema（query + thread_id）基线契约。
- **多轮记忆**：thread_id 用 `crypto.randomUUID()` 生成，会话期间不变。
- **图表降级**：Echarts 加载失败或结果不适合图表时，自动降级为表格展示，不阻塞主流程。
- **防 XSS**：SQL 与表格内容用 React 默认转义（`{value}` 插值），禁止 `dangerouslySetInnerHTML`。
- **复制兼容**：`navigator.clipboard` 不可用时降级 `execCommand`。

## 验收标准

- [ ] Vite 项目可 `npm run dev` 启动
- [ ] 输入问题 → SSE 流式 → 进度步骤 + SQL 折叠 + 结果图表/表格
- [ ] 多轮追问「那华东呢」结合上下文正确
- [ ] 单值结果渲染大数字卡片，分组结果渲染柱状图
- [ ] 图表失败降级为表格
