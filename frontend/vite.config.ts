import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000'

  return {
    plugins: [react()],
    build: {
      // The Podsumowanie page carries the chart library (about 520 kB, 145 kB gzipped); it
      // loads only on that page.
      chunkSizeWarningLimit: 600,
      rolldownOptions: {
        output: {
          // Libraries change less often than the app, so browsers keep them cached across
          // deploys. Form and chart libraries stay with the lazy pages that use them.
          codeSplitting: {
            groups: [
              {
                name: 'react',
                test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/,
                priority: 3,
              },
              {
                name: 'mantine',
                test: /node_modules[\\/]@mantine[\\/](?!charts[\\/])/,
                priority: 2,
              },
              {
                name: 'libs',
                test: /node_modules[\\/](react-router|@tanstack|i18next|react-i18next|dayjs)[\\/]/,
                priority: 1,
              },
            ],
          },
        },
      },
    },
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
