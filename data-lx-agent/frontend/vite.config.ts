import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
// 从 vitest/config 引入 defineConfig（而不是 vite）：
// 二者的返回值完全相同，但只有这一份的类型里带 `test` 段。
// 用 vite 的 defineConfig 加 test 会直接类型报错，而 tsc -b 会检查本文件。
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // 4 条测试全是纯函数测试（applyChunk / consumeBlock），不渲染组件，
  // 所以不需要 jsdom / happy-dom / @testing-library。
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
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
