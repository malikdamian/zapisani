import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  return {
    plugins: [react()],
    server: {
      // The SPA and the API share one origin, as in production (session cookie + CSRF).
      proxy: {
        '/api': env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000',
        '/admin': env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000',
        '/static': env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000',
      },
    },
  }
})
