/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  cacheDir: '.cache/vite',
  server: { port: 5173, strictPort: true },
  test: {
    fsModuleCachePath: '.cache/vitest',
    pool: 'threads',
    environment: 'jsdom',
    globals: false,
    setupFiles: ['./src/test/setup.ts'],
    restoreMocks: true,
  },
})
