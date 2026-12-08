import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000'

  return {
    plugins: [react()],
    server: {
      // The SPA and the API share one origin, as in production (session cookie + CSRF).
      // The proxy keeps the browser's Host header, like Caddy in production; otherwise
      // Django's CSRF check rejects requests whose Origin does not match the host.
      proxy: Object.fromEntries(
        ['/api', '/admin', '/static'].map((path) => [path, { target, changeOrigin: false }]),
      ),
    },
  }
})
