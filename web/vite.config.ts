import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

/** The headers the host adds, so that the browser tests run under the same content policy. */
function hostedHeaders(): Record<string, string> {
  const hosting = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'))
  return Object.fromEntries(hosting.headers[0].headers.map((h: { key: string; value: string }) => [h.key, h.value]))
}

export default defineConfig(({ isPreview }) => ({
  plugins: [react()],
  worker: { format: 'es' },
  build: { chunkSizeWarningLimit: 1500 },
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
    },
  },
  preview: isPreview ? { headers: hostedHeaders() } : undefined,
}))
