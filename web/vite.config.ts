import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // `/api` is the local analysis server (`python -m engine.serve`); without it Evolution offers only the baseline.
  server: {
    host: '0.0.0.0',
    port: 4100,
    strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8765', changeOrigin: false } },
  },
  test: { include: ['src/**/*.test.{ts,tsx}'], environment: 'node' },
  preview: { host: '0.0.0.0', port: 4100, strictPort: true },
})
