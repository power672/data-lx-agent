# Spec: React 组件拆分设计（升级三）

## 目标

把单文件 `test_client.html` 重构为 React 组件化应用，职责清晰、可复用、可测试。

## 目录结构

```
frontend/
├── index.html
├── package.json
├── vite.config.js
└── src/
    ├── main.jsx                # React 入口
    ├── App.jsx                 # 根组件
    ├── api/
    │   └── sse.js              # SSE 客户端封装（fetch + ReadableStream）
    ├── hooks/
    │   └── useQuery.js         # 查询状态管理 hook
    ├── components/
    │   ├── ChatInput.jsx       # 输入框 + 发送
    │   ├── ProgressSteps.jsx   # 进度步骤
    │   ├── SqlPanel.jsx        # 折叠 SQL + 复制
    │   ├── ResultPanel.jsx     # 结果容器（分发图表/表格）
    │   ├── ResultChart.jsx     # Echarts 图表
    │   ├── ResultTable.jsx     # 结果表格
    │   └── MessageList.jsx     # 多轮对话消息列表
    └── styles/                 # 样式
```

## 组件职责与 Props

### 1. App（根组件）

- 职责：持有会话级状态 `thread_id`（`crypto.randomUUID()`）、消息列表、当前查询状态。
- 状态：`messages: Message[]`（多轮）、`current: QueryState | null`。

### 2. ChatInput

- Props：`disabled: bool`、`onSend: (query: string) => void`。
- 职责：输入框 + 发送按钮，回车发送，发送中禁用。

### 3. ProgressSteps

- Props：`steps: { text: string; status: 'running'|'success'|'error' }[]`。
- 职责：渲染阶段步骤列表，最后一个 running 高亮。

### 4. SqlPanel

- Props：`sql: string | null`。
- 职责：`<details>` 折叠区，展示 SQL 代码块 + 一键复制按钮。

### 5. ResultPanel

- Props：`result: list<dict> | null`。
- 职责：分析 result 形态，分发到 ResultChart 或 ResultTable（调用 `analyzeResult`）。

### 6. ResultChart

- Props：`data: { dim: string; metric: string; rows: list<dict> }`。
- 职责：用 Echarts 渲染柱状图/饼图，失败时降级为空状态。

### 7. ResultTable

- Props：`result: list<dict>`。
- 职责：渲染 HTML 表格（列名取自首行 keys）。

### 8. MessageList

- Props：`messages: Message[]`。
- 职责：多轮对话气泡列表，每条消息含「问题 + 进度 + SQL + 结果」。

## 核心 Hook 设计（useQuery）

```js
// 职责：封装 SSE 流式查询，维护当前轮次的 stage/sql/result/error
const { current, loading, send } = useQuery(threadId);
// send(query) 发起请求，内部 fetch + ReadableStream 解析 SSE，
// 实时更新 current.steps / current.sql / current.result / current.error
```

## 验收标准

- [ ] 组件职责单一，无相互直接操作 DOM 的越权
- [ ] ChatInput / ProgressSteps / SqlPanel / ResultTable 为纯展示组件（受控）
- [ ] SSE 解析逻辑集中在 `api/sse.js`，组件不重复实现
- [ ] React 默认转义，SQL/表格内容防 XSS
