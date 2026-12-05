import { defineConfig } from '@playwright/test'

// Needs the city snapshot in place: uv run --project api python scripts/fetch_context.py
export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  workers: 1,
  use: {
    baseURL: process.env.BASE_URL ?? 'http://localhost:4173',
    viewport: { width: 1440, height: 900 },
    channel: 'chromium',
    launchOptions: { args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] },
  },
  webServer: process.env.BASE_URL ? undefined : [
    { command: 'cd ../api && uv run uvicorn app.main:app --port 8000', url: 'http://localhost:8000/health', reuseExistingServer: true },
    { command: 'npm run build && npx vite preview --port 4173 --strictPort', url: 'http://localhost:4173', reuseExistingServer: true },
  ],
})
