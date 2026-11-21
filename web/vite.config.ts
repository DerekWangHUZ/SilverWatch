import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [vue()],
    server: {
      host: '127.0.0.1',
      proxy: { '/api': { target: env.SILVERWATCH_PROXY_TARGET || 'http://127.0.0.1:8000', ws: true } },
    },
    build: {
      chunkSizeWarningLimit: 650,
      rollupOptions: { output: { manualChunks(id) {
        if (id.includes('/node_modules/echarts/') || id.includes('/node_modules/zrender/')) return 'charts'
      } } },
    },
  }
})
