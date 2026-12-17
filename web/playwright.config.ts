import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 15000,
  use: {
    baseURL: 'http://127.0.0.1:18080',
    viewport: { width: 375, height: 812 },
  },
})
