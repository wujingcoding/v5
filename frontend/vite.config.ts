/** 本地联调代理。Vite 负责开发构建，发布后交给 FastAPI 同源托管。 */
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', proxy: { '/api': 'http://127.0.0.1:8115' } },
  build: { chunkSizeWarningLimit: 680 },
})
