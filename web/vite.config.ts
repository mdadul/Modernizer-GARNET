import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

/** Must match `modernize-web` defaults in `legacy_modernizer.web_server.main`. */
const apiHost = process.env.MODERNIZER_WEB_HOST || '127.0.0.1'
const apiPort = process.env.MODERNIZER_WEB_PORT || '8765'
const apiTarget = `http://${apiHost}:${apiPort}`

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
