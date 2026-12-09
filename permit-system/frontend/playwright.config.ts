import { defineConfig } from '@playwright/test'

// E2E tests assume the backend (:8000) and the frontend dev server (:5173) are already running.
// Run:  pnpm exec playwright install chromium && pnpm run test:e2e
export default defineConfig({
  testDir: './tests',
  timeout: 60_000,
  retries: 0,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
  },
})
