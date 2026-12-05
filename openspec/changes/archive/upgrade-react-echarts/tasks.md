# Tasks: 升级三 · React + Echarts 前端重构

> 依赖关系与执行顺序。任务编号 U1–U6（承接 T1–T21 与升级一二）。
> 状态标记：[x] 已完成 · [~] 部分完成 · [ ] 待办

## 依赖关系

```
U1 React 脚手架（Vite + React + Echarts）
  ↓
U2 SSE 客户端封装（useSSE Hook）
  ↓
U3 基础组件（Sidebar / ChatArea / SqlBlock / ChartPanel）
  ↓
U4 Echarts 图表（ChartPanel + chartMapping 数据映射）
  ↓
U5 多轮对话 UI（MessageList + App 组装）
  ↓
U6 联调验证（对真实后端 + SSE 流式 + 图表）
```

## 任务清单

| ID | 任务 | spec 文件 | 依赖 | 状态 |
| --- | --- | --- | --- | --- |
| U1 | React 脚手架 | specs/react-components.md | 无 | [x] 完成 |
| U2 | SSE 客户端 | specs/react-components.md | U1 | [x] 完成 |
| U3 | 基础组件 | specs/react-components.md | U2 | [x] 完成 |
| U4 | Echarts 图表 | specs/chart-mapping.md | U3 | [x] 完成 |
| U5 | 多轮对话 UI | specs/react-components.md | U3 | [x] 完成 |
| U6 | 联调验证 | specs/chart-mapping.md | U5 | [x] 完成 |

## 各任务关键点

### U1 React 脚手架 [x]
- [x] `frontend/` 目录（`E:\学习\智数\data-lx-agent\frontend`，node_modules 落 E 盘）
- [x] Vite 8 + React 19 + TypeScript 7
- [x] 安装 `echarts` + `tailwindcss` + `@tailwindcss/vite`
- [x] npm 缓存/全局转移 E 盘（cache=`E:\学习\智数\npm-cache`，prefix=`E:\学习\智数\npm-global`）
- [x] registry 更新为 `https://registry.npmmirror.com`
- [x] `vite.config.ts` 配 Tailwind 插件 + `/api` 代理到后端 8000

### U2 SSE 客户端 [x]
- [x] `hooks/useSSE.ts`（实际命名，替代 spec 里的 api/sse.js + useQuery.js）
- [x] `fetch` + `ReadableStream` + `TextDecoder`，按 `\n\n` 切分，提取 `data:` 行
- [x] 处理 `thread_id` 状态（`crypto.randomUUID()`，useRef 持久，`newThread()` 重置）
- [x] 维护 `steps/sql/result/error` 四字段状态（遵循 sse-protocol 基线）
- [x] 忽略 `: ping` 心跳注释行

### U3 基础组件 [x]
> Apply 阶段细化命名（用户要求）：Sidebar / ChatArea / SqlBlock / ChartPanel

- [x] Sidebar（侧边栏：标题 + 新建会话 + 会话 ID 展示）
- [x] ChatArea（聊天区：输入框 + 进度步骤 + SQL + 结果，整合 ChatInput/ProgressSteps）
- [x] SqlBlock（代码块：`<details>` 折叠 + 复制按钮，防 XSS）
- [x] ChartPanel 内嵌 ResultTable（表格渲染，列名取首行 keys）

### U4 Echarts 图表 [x]
- [x] `lib/chartMapping.ts`：`resultToChart`（第一列 X 轴、第二列 Y 轴）+ `analyzeResult`（single/chart/table/empty）
- [x] ChartPanel 用 Echarts 渲染柱状图，含 resize 自适应 + dispose 清理
- [x] 单值渲染大数字卡片、复杂结果渲染表格、图表失败降级

### U5 多轮对话 UI [x]
- [x] App 持 `thread_id`（crypto.randomUUID），会话期间不变
- [x] `newThread()` 新建会话（重置 thread_id + 清空消息列表）
- [x] MessageList 聊天流：用户提问气泡（右对齐）+ AI 回复（左对齐，含进度+SQL+图表）
- [x] useSSE 累积 messages，查询完成自动追加，新建会话清空
- [x] UI 精装修：气泡悬浮阴影、进度条动态过渡（animate-pulse）、单值卡片渐变、柱状图呼吸感动画（elasticOut + 渐变 + 圆角）、发送按钮 loading 转圈防重复点击

### U6 联调验证 [x]
- [x] 技术验证：dev server 启动、tsc 类型检查通过、通过代理 POST /api/query 完整 SSE 链路通
- [x] 浏览器联调：进度条、SQL 折叠、单值卡片、Echarts 柱状图均渲染正常（用户已确认）

## 建议执行批次

| 批次 | 任务 | 状态 |
|---|---|---|
| Batch 1 | U1 + U2（脚手架 + SSE 客户端） | [x] |
| Batch 2 | U3（基础组件） | [x] |
| Batch 3 | U4 + U5（图表 + 多轮 UI） | [x] |
| Batch 4 | U6（联调验证） | [x] |

## DoD

- [x] Vite 项目 `npm run dev` 可启动
- [x] SSE 四字段（stage/sql/result/error）正确解析渲染
- [x] analyzeResult 对 4 种形态返回正确 ViewSpec
- [x] 图表失败降级表格，不阻塞主流程
- [x] 遵循 sse-protocol / query-api 基线契约
- [x] 多轮追问「那华东呢」结合上下文正确（后端 + 前端 UI 均已验证）
