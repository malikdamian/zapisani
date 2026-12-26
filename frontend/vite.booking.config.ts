import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// The public booking page (ADR 016): its own page, host and build, next to the staff app.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000'

  return {
    root: 'booking',
    plugins: [react()],
    build: { outDir: '../dist-booking', emptyOutDir: true },
    server: {
      port: 5174,
      strictPort: true,
      // Only the public part of the API, as on the page's own host in production.
      proxy: { '/api/public': { target, changeOrigin: false } },
    },
  }
})
