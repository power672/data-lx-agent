import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
// 从 vitest/config 引入 defineConfig（而不是 vite）：
// 二者的返回值完全相同，但只有这一份的类型里带 `test` 段。
// 用 vite 的 defineConfig 加 test 会直接类型报错，而 tsc -b 会检查本文件。
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // 全局 node 环境：sse.test.ts（4 条纯函数）与 lib/session.test.ts（4 条 localStorage 纯函数）都留在 node，更轻。
  // Scenario 测试（App.test.tsx，要渲染组件）用文件头 `// @vitest-environment jsdom` 单独切环境，
  // 不改这里的全局 node——否则纯函数测试会被迫起 DOM。
  test: {
    environment: 'node',
    include: ['src/**/*.test.{ts,tsx}'],
  },
  server: {
    port: 5173,
    // 代理后端接口，前端用相对路径 /api 即可（避免 CORS 与写死地址）
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
