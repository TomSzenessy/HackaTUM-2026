import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { host: '0.0.0.0', port: 4100, strictPort: true },
  test: { include: ['src/**/*.test.{ts,tsx}'], environment: 'node' },
  preview: { host: '0.0.0.0', port: 4100, strictPort: true },
})
